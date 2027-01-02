"""Staff-side identity mutations: create, rename/re-threshold, revoke.

Status and key material change only through ``services_enrollment`` (activation,
rotation, reactivation) and ``revoke_device`` here. PATCH reaches ``update_device``,
which accepts exactly ``name`` and ``offline_threshold_seconds``.
"""

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.devices.models import AdapterCommand, AdapterWatch, Device, DeviceCommand, PrinterJob
from apps.devices.services_enrollment import (
    _device_makerspace_id,
    open_enrollment,
    revoke_open_enrollments,
)
from apps.devices.services_events import EventType, record_device_event
from apps.devices.services_locks import lock_tenant, require_staff_device_management
from apps.devices.shared_authority import require_device_authority

UPDATABLE_FIELDS = ("name", "offline_threshold_seconds")


def create_device(actor, makerspace_id, *, kind, name, offline_threshold_seconds=300):
    with transaction.atomic():
        makerspace = lock_tenant(makerspace_id)
        require_staff_device_management(actor, makerspace.pk)
        from apps.managed_hosting.extra_quotas import check_extra_quota
        check_extra_quota(makerspace, "devices")  # decision 284: typed 409 devices_quota_reached
        if kind == Device.Kind.ADAPTER:  # decision 312: 404 while the switch is off; own limit key
            from apps.devices.adapter_access import require_adapters
            require_adapters(makerspace_id)
            check_extra_quota(makerspace, "adapter_bridges")
        device = Device.objects.create(
            makerspace=makerspace, kind=kind, name=name,
            offline_threshold_seconds=offline_threshold_seconds, created_by=actor,
        )
        record_device_event(makerspace, device, EventType.CREATED, actor=actor)
        enrollment, token = open_enrollment(actor, makerspace, device)
    return device, enrollment, token


def update_device(actor, device_id, changes):
    unknown = set(changes) - set(UPDATABLE_FIELDS)
    if unknown:
        raise ValueError(f"Not updatable: {sorted(unknown)}")
    makerspace_id = _device_makerspace_id(device_id)
    with transaction.atomic():
        makerspace = lock_tenant(makerspace_id)
        require_staff_device_management(actor, makerspace.pk)
        device = Device.objects.select_for_update().get(pk=device_id, makerspace=makerspace)
        diff = {
            field: {"before": getattr(device, field), "after": value}
            for field, value in changes.items()
            if getattr(device, field) != value
        }
        if not diff:
            return device
        for field, values in diff.items():
            setattr(device, field, values["after"])
        device.save(update_fields=sorted(diff))
        record_device_event(
            makerspace, device, EventType.UPDATED, actor=actor, details={"changes": diff},
        )
    return device


def revoke_device(actor, device_id):
    makerspace_id = _device_makerspace_id(device_id)
    with transaction.atomic():
        makerspace = lock_tenant(makerspace_id)
        require_staff_device_management(actor, makerspace.pk)
        device = Device.objects.select_for_update().get(pk=device_id, makerspace=makerspace)
        if device.status == Device.Status.REVOKED:
            return device
        require_device_authority(actor, device)
        now = timezone.now()
        revoke_open_enrollments(actor, device, now)
        previous = device.status
        device.status = Device.Status.REVOKED
        device.revoked_at = now
        device.revoked_by = actor
        device.save(update_fields=["status", "revoked_at", "revoked_by"])
        adapter_commands = AdapterCommand.objects.filter(device=device, status__in=("queued", "leased")).update(
            status=AdapterCommand.Status.EXPIRED, result_code="device_revoked", completed_at=now,
            lease_expires_at=None, lease_token_digest=None)
        printer_commands = DeviceCommand.objects.filter(device=device, status__in=("queued", "leased")).update(
            status=DeviceCommand.Status.CANCELLED, last_error_code="device_revoked", updated_at=now,
            lease_expires_at=None, lease_token_digest=None)
        printer_jobs = PrinterJob.objects.filter(device=device, state=PrinterJob.State.AWAITING).update(
            state=PrinterJob.State.CANCELLED)
        watches = AdapterWatch.objects.filter(binding__device=device, status=AdapterWatch.Status.ACTIVE).update(
            status=AdapterWatch.Status.ENDED, ended_at=now)
        record_device_event(makerspace, device, EventType.REVOKED, actor=actor, details={"status": previous})
        if any((adapter_commands, printer_commands, printer_jobs, watches)):
            audit.record(actor, "devices.revocation_work_cancelled", makerspace=makerspace, target=device, meta={
                "cancelled_adapter_commands": adapter_commands, "cancelled_printer_commands": printer_commands,
                "cancelled_printer_jobs": printer_jobs, "ended_watches": watches,
            })
    return device
