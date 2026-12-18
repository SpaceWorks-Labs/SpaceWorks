"""Label adapter scope and lock order: tenant -> device -> command -> label -> batch."""
from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.devices.errors_labels import LabelConflict
from apps.devices.models import Device, LabelPrintCommand
from apps.devices.services_locks import lock_tenant
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.guards import require_module
from apps.operations.models import QrPrintBatch

MODULES = ("devices", "qr_print_batches")


def prints_labels(device, *, lock=False):
    """A label printer, or an adapter with an enabled binding serving ``label.print`` (decision 312)."""
    if device.kind == Device.Kind.LABEL_PRINTER:
        return True
    if device.kind != Device.Kind.ADAPTER:
        return False
    from apps.devices.models import AdapterBinding
    bindings = AdapterBinding.objects.filter(
        device=device, makerspace_id=device.makerspace_id, enabled=True, capabilities__contains=["label.print"])
    return (bindings.select_for_update() if lock else bindings).exists()


def require_adapter(makerspace_id):
    for key in MODULES:
        require_module(makerspace_id, key)


def authorize_staff(actor, makerspace_id):
    require_adapter(makerspace_id)
    if not rbac.can(actor, rbac.Action.MANAGE_QR, makerspace_id):
        raise PermissionDenied()


def scoped_batches(actor):
    return rbac.scope_by_action(actor, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all())


def locked_label_device(principal):
    makerspace = lock_tenant(principal.makerspace_id)
    require_adapter(makerspace.pk)
    device = get_object_or_404(Device.objects.select_for_update(),
                               pk=principal.device_id, makerspace=makerspace)
    if device.status != Device.Status.ACTIVE or device.key_version != principal.key_version:
        raise PermissionDenied(gettext("Device authorization is no longer active."))
    if device.kind == Device.Kind.ADAPTER:
        from apps.devices.adapter_access import require_adapters
        require_adapters(makerspace.pk)
    if not prints_labels(device, lock=True):
        raise PermissionDenied(gettext("Device authorization is no longer active."))
    return makerspace, device


def owned_label(device, label_id, *, allow_result_replay=False, conceal=False):
    from apps.devices.models_commands import DeviceCommand

    identity = get_object_or_404(LabelPrintCommand.objects.filter(device=device,
        makerspace_id=device.makerspace_id).values("command_id"), pk=label_id)
    command = get_object_or_404(DeviceCommand.objects.select_for_update(),
        pk=identity["command_id"], device=device, makerspace_id=device.makerspace_id)
    label = LabelPrintCommand.objects.select_for_update().get(pk=label_id)
    if command.device_key_version != device.key_version:
        if conceal:
            raise NotFound()
        raise PermissionDenied(gettext("Command belongs to a previous device key."))
    if command.kind != "label_print" or (not allow_result_replay and command.status != DeviceCommand.Status.ACKNOWLEDGED):
        raise LabelConflict(gettext("Command must be acknowledged and not cancelled."))
    return label, command


def delivery_target(makerspace, device, command):
    """Return None for generic polling; caller commits cancellation, not a 400 rollback."""
    label = LabelPrintCommand.objects.select_for_update().filter(
        command=command, device=device, makerspace=makerspace).first()
    if (label is None or not prints_labels(device)
            or command.device_key_version != device.key_version
            or label.result in [LabelPrintCommand.Result.SUCCEEDED, LabelPrintCommand.Result.FAILED]
            or not all(module_enabled(makerspace, key) for key in MODULES)):
        return None
    if device.kind == Device.Kind.ADAPTER:
        try:
            require_label_binding(device, label)
        except NotFound:
            return None
    batch = QrPrintBatch.objects.select_for_update().filter(pk=label.batch_id,
        makerspace=makerspace, status=QrPrintBatch.Status.PRINTED).first()
    return label if batch is not None else None


def locked_batch(label, device, *, check_contents=True):
    batch = QrPrintBatch.objects.select_for_update().filter(
        pk=label.batch_id, makerspace_id=device.makerspace_id,
        status=QrPrintBatch.Status.PRINTED).first()
    if check_contents and batch is not None and batch.items.count() != label.item_count_snapshot:
        raise ValidationError(gettext("Label batch contents changed."))
    return batch


def require_label_binding(device, label, *, check_feature=True):
    """An adapter label is pinned to the binding that originally queued it."""
    from apps.devices.adapter_access import locked_report_binding
    from apps.devices.models import AdapterCommand
    from apps.devices.report_replay import target_audits

    queued_id = target_audits(device).filter(
        action="devices.adapter_label_queued", meta__label_command_id=str(label.pk),
    ).order_by("pk").values_list("meta__command_id", flat=True).first()
    command = AdapterCommand.objects.filter(
        pk=queued_id, makerspace_id=device.makerspace_id, device=device, device_key_version=device.key_version,
        capability="label.print", command="print", params__label_command_id=str(label.pk),
    ).first()
    if command is None:
        raise NotFound()
    binding = locked_report_binding(device, "label.print", binding_id=command.binding_id,
                                    check_feature=check_feature)
    if command.created_at < binding.created_at:
        raise NotFound()
    return binding
