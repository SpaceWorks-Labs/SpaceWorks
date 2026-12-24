"""Shared staff scope and locked adapter validation, without snapshot-based authority."""
from django.utils.translation import gettext
from django.db.models import Q
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.core.lock_order import lock_domain_parent
from apps.devices.member_scope import narrow_jobs
from apps.devices.models import AdapterBinding, Device, DeviceCommand, PrinterDeviceBinding, PrinterJob
from apps.devices.report_replay import require_job_generation
from apps.devices.services_locks import lock_tenant
from apps.machines.access import can_manage_machine, scope_manageable_machines_for_actor
from apps.machines.models import Machine, MachineServiceRequest
from apps.makerspaces.guards import require_module

ADAPTER_MODULES = ("devices", "machines", "machine_service")


def require_adapter(makerspace_id):
    for key in ADAPTER_MODULES:
        require_module(makerspace_id, key)


def authorize_staff(actor, makerspace_id, machine=None):
    require_adapter(makerspace_id)
    if not rbac.can(actor, rbac.Action.MANAGE_DEVICES, makerspace_id):
        raise PermissionDenied()
    if machine is not None and not can_manage_machine(actor, machine):
        raise PermissionDenied(gettext("Machine is outside your management scope."))


def scope_printers(actor, queryset):
    scoped = rbac.scope_by_action(actor, rbac.Action.MANAGE_DEVICES, queryset)
    machines = scope_manageable_machines_for_actor(actor, Machine.objects.all())
    historical = rbac.scope_by_action(actor, rbac.Action.MANAGE_MAKERSPACE, queryset).filter(machine__isnull=True)
    rows = scoped.filter(Q(machine_id__in=machines.values("pk")) | Q(pk__in=historical.values("pk")))
    # Decision 2240: a binding is the machine's, a job is a person's and follows that person's unit.
    return narrow_jobs(rows, actor) if queryset.model is PrinterJob else rows


def lock_printer_tenant(makerspace_id):
    return lock_tenant(makerspace_id, mapped_write=True)


def locked_device(principal, *, gate=None):
    makerspace = lock_printer_tenant(principal.makerspace_id)
    if gate is not None:
        gate(makerspace.pk)
    device = Device.objects.select_for_update().filter(pk=principal.device_id, makerspace=makerspace).first()
    if device is None or device.status != Device.Status.ACTIVE or device.key_version != principal.key_version:
        raise PermissionDenied(gettext("Device authorization is no longer active."))
    return makerspace, device


def owned_command(device, command_id, *, staff_review=False, conceal_previous_key=False):
    command = DeviceCommand.objects.select_for_update().filter(pk=command_id, device=device, makerspace_id=device.makerspace_id).first()
    if command is None:
        raise NotFound()
    if not staff_review and command.device_key_version != device.key_version:
        if conceal_previous_key:
            raise NotFound()
        raise PermissionDenied(gettext("Command belongs to a previous device key."))
    return command


JOB_KINDS = (Device.Kind.PRINTER, Device.Kind.ADAPTER)


def jobs_in_command_scope(device, machine):
    """Jobs pinned to the device's current credential and authorized machine."""
    return PrinterJob.objects.filter(
        device=device, makerspace_id=device.makerspace_id, machine=machine,
        command__device=device, command__makerspace_id=device.makerspace_id,
        command__device_key_version=device.key_version,
        service_request__makerspace_id=device.makerspace_id, service_request__assigned_machine=machine,
    )


def current_job_in_binding(device, binding, jobs):
    prior = jobs_in_command_scope(device, binding.machine).filter(
        pk__in=jobs.values("pk"), created_at__gte=binding.created_at,
    ).first()
    if prior is not None:
        try:
            require_job_generation(prior, device, binding)
        except NotFound:
            return None
    return prior


def target_binding(device, machine, *, lock=True):
    """The device's enabled binding on ``machine``: a printer binding, or an adapter binding serving ``job.dispatch``.

    Staff can opt in to auto-apply on either binding type. Adapter bindings store the flag in their own config.
    """
    if machine is None:
        return None
    if device.kind == Device.Kind.ADAPTER:
        rows = AdapterBinding.objects.filter(
            device=device, machine=machine, target_type="machine", makerspace_id=device.makerspace_id,
            enabled=True, capabilities__contains=["job.dispatch"])
    else:
        rows = PrinterDeviceBinding.objects.filter(
            device=device, machine=machine, makerspace_id=device.makerspace_id, enabled=True)
    return (rows.select_for_update(of=("self",)) if lock else rows).first()


def auto_applies(binding):
    """A printer binding's flag, or an adapter binding's own ``config.auto_apply_terminal`` (off unless staff set it)."""
    if isinstance(binding, AdapterBinding):
        return bool((binding.config or {}).get("auto_apply_terminal") is True)
    return bool(getattr(binding, "auto_apply_terminal", False))


def require_running_request(request):
    if request.status != MachineServiceRequest.Status.IN_PROGRESS:
        raise ValidationError(gettext("Printer request must be in progress."))


def lock_job_parents(device, jobs):
    """Lock scoped requests and machines before any command in this set."""
    pairs = list(jobs.values_list("service_request_id", "machine_id"))
    if not pairs:
        return
    request_ids, machine_ids = zip(*pairs)
    for model, ids in ((MachineServiceRequest, request_ids), (Machine, machine_ids)):
        list(lock_domain_parent(
            (device.makerspace_id,), model.objects.filter(pk__in=set(ids) - {None}),
            role="lock_only", strength="key_share", pii_tenants=(),
        ))


def live_target(job, device, *, require_running=True, conceal=False, check_modules=True, lock=True):
    """Resolve target authority. Command holders have already locked its parents."""
    if check_modules:
        require_adapter(device.makerspace_id)
    if device.kind not in JOB_KINDS or job.device_id != device.pk or job.makerspace_id != device.makerspace_id:
        raise ValidationError(gettext("Invalid printer job ownership."))
    if check_modules and device.kind == Device.Kind.ADAPTER and conceal:
        from apps.devices.adapter_access import require_adapters
        require_adapters(device.makerspace_id)
    requests = MachineServiceRequest.objects.filter(pk=job.service_request_id, makerspace_id=device.makerspace_id)
    machines = Machine.objects.filter(pk=job.machine_id, makerspace_id=device.makerspace_id, is_active=True)
    request = (requests.select_for_update(of=("self",)) if lock else requests).first()
    machine = (machines.select_for_update(of=("self",)) if lock else machines).first()
    binding = target_binding(device, machine, lock=lock)
    if request is None or machine is None or binding is None or request.assigned_machine_id != machine.pk:
        if conceal:
            raise NotFound()
        raise ValidationError(gettext("Printer target is no longer available."))
    if conceal:
        require_job_generation(job, device, binding)
    if require_running:
        require_running_request(request)
    return request, machine, binding


def owned_job(device, job_id, *, staff_review=False, conceal_previous_key=False):
    require_adapter(device.makerspace_id)
    if device.kind not in JOB_KINDS:
        raise PermissionDenied(gettext("A printer or adapter device is required."))
    # Resolve identity first, then use the same command -> job lock order as delivery.
    jobs = PrinterJob.objects.filter(pk=job_id, device=device, makerspace_id=device.makerspace_id)
    if conceal_previous_key:
        jobs = jobs.filter(command__device=device, command__makerspace_id=device.makerspace_id,
                           command__device_key_version=device.key_version)
    candidate = jobs.first()
    if candidate is None:
        raise NotFound()
    if conceal_previous_key:
        live_target(candidate, device, require_running=False, conceal=True, check_modules=False, lock=False)
    jobs = jobs.filter(command_id=candidate.command_id, service_request_id=candidate.service_request_id,
                       machine_id=candidate.machine_id)
    lock_job_parents(device, jobs)
    command = owned_command(device, candidate.command_id, staff_review=staff_review,
                            conceal_previous_key=conceal_previous_key)
    job = jobs.select_for_update(of=("self",)).first()
    if job is None:
        raise NotFound()
    return job, command
