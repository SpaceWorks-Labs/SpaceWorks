"""At-least-once delivery, DB ownership and bounded lazy expiry (no scheduler needed)."""
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError

from apps.devices import protocol
from apps.devices.adapter_access import adapters_enabled, require_adapters
from apps.devices.errors_printers import LeaseExpired, PrinterConflict
from apps.devices.models import Device, DeviceCommand, LabelPrintCommand, PrinterJob
from apps.devices.printer_access import live_target, lock_job_parents, locked_device, owned_command
from apps.devices.services_printer_events import record
from apps.makerspaces.guards import require_module


JOB_COMMAND_KINDS = ("printer_job", "adapter_job")


def retry_at(now, attempts):
    return now + timedelta(seconds=min(3600, 2 ** min(attempts, 12)))


def cancel_command(makerspace, device, command, *, job=None, code="target_unavailable", actor=None):
    if command.kind == "label_print":
        from apps.devices.services_label_delivery import cancel_label
        cancel_label(makerspace, device, command, label=job, code=code)
        return
    command.status = DeviceCommand.Status.CANCELLED
    command.last_error_code = code
    command.lease_token_digest = None
    command.lease_expires_at = None
    command.save(update_fields=["status", "last_error_code", "lease_token_digest", "lease_expires_at", "updated_at"])
    if job and job.state != PrinterJob.State.APPLIED:
        job.state = PrinterJob.State.CANCELLED
        job.save(update_fields=["state"])
    record(makerspace, device, "printer_job_cancelled", actor=actor, command=command, job=job, outcome=code)


def validate_delivery_target(makerspace, device, command):
    if command.kind == "label_print":
        from apps.devices.label_access import delivery_target
        label = delivery_target(makerspace, device, command)
        if label is None:
            cancel_command(makerspace, device, command)
        return label
    # Unknown kinds are never delivered.
    job = PrinterJob.objects.select_for_update(of=("self",)).filter(
        command=command, device=device, makerspace=makerspace,
    ).first()
    try:
        if command.device_key_version != device.key_version or command.kind not in JOB_COMMAND_KINDS or job is None:
            raise ValidationError(gettext("Unknown or stale command."))
        live_target(job, device, conceal=True)
        from apps.devices.tagout_hold import TAGGED_OUT, held_out
        if command.status != DeviceCommand.Status.ACKNOWLEDGED and held_out(job.machine_id):
            cancel_command(makerspace, device, command, job=job, code=TAGGED_OUT)
            return None
    except (ValidationError, NotFound):
        # A switched-off adapter module is a permanent reason not to deliver, like a stale target.
        cancel_command(makerspace, device, command, job=job)
        return None
    return job


def expire_lease(makerspace, device, command, now, *, job=None):
    if command.status != DeviceCommand.Status.LEASED or command.lease_expires_at > now:
        return False
    failed = command.attempts >= settings.DEVICE_COMMAND_MAX_ATTEMPTS
    command.status = DeviceCommand.Status.DELIVERY_FAILED if failed else DeviceCommand.Status.QUEUED
    command.next_attempt_at = retry_at(now, command.attempts)
    command.lease_token_digest = None
    command.lease_expires_at = None
    command.last_error_code = "lease_expired"
    command.save(update_fields=["status", "next_attempt_at", "lease_token_digest", "lease_expires_at", "last_error_code", "updated_at"])
    if failed:
        if command.kind == "label_print":
            from apps.devices.services_label_delivery import fail_label
            fail_label(makerspace, device, command, label=job, code="lease_expired")
        elif job:
            job.state = PrinterJob.State.CANCELLED
            job.save(update_fields=["state"])
        record(makerspace, device, "command_delivery_failed", command=command,
               job=job if command.kind in JOB_COMMAND_KINDS else None,
               label=job if command.kind == "label_print" else None, outcome="lease_expired")
    return True


def lease_command(principal, *, now=None, kinds=None, gate=None, serializer=None):
    """Lease the next command. ``kinds`` narrows it (the adapter job lease); the generic route never delivers an
    ``adapter_job`` because those carry an adapter-shaped lease the printer protocol cannot read."""
    if serializer is not None:
        serializer.validate_storable(serializer.initial_data)
    now = now or timezone.now()
    with transaction.atomic():
        makerspace, device = locked_device(principal, gate=gate)
        if serializer is not None:
            require_module(makerspace.pk, "devices")
            serializer.is_valid(raise_exception=True)
        if kinds is None and device.kind == Device.Kind.ADAPTER and not adapters_enabled(makerspace.pk):
            return None
        candidates = DeviceCommand.objects.filter(
            device=device, makerspace=makerspace, status__in=["queued", "leased"],
            next_attempt_at__lte=now)
        candidates = (candidates.filter(kind__in=kinds) if kinds else candidates.exclude(kind="adapter_job")
                      ).order_by("created_at", "id")
        candidate_ids = list(candidates.values_list("pk", flat=True))
        lock_job_parents(device, PrinterJob.objects.filter(
            command_id__in=candidate_ids, device=device, makerspace=makerspace))
        for command in candidates.filter(pk__in=candidate_ids).select_for_update(skip_locked=True, of=("self",)):
            job = validate_delivery_target(makerspace, device, command)
            if job is None:
                continue
            if expire_lease(makerspace, device, command, now, job=job):
                continue
            if command.status != DeviceCommand.Status.QUEUED:
                continue
            if command.kind == "adapter_job":
                from apps.devices.services_adapter_safety import area_blocked
                from apps.devices.printer_access import target_binding
                gate = target_binding(device, job.machine)
                if gate is None or area_blocked(gate):
                    continue  # stays queued until the area is confirmed clear (server-enforced)
            if command.attempts >= settings.DEVICE_COMMAND_MAX_ATTEMPTS:
                command.status = DeviceCommand.Status.DELIVERY_FAILED
                command.save(update_fields=["status", "updated_at"])
                if command.kind == "label_print":
                    from apps.devices.services_label_delivery import fail_label
                    fail_label(makerspace, device, command, label=job, code="attempts_exhausted")
                else:
                    job.state = PrinterJob.State.CANCELLED
                    job.save(update_fields=["state"])
                record(makerspace, device, "command_delivery_failed", command=command,
                       job=job if command.kind in JOB_COMMAND_KINDS else None,
                       label=job if command.kind == "label_print" else None, outcome="attempts_exhausted")
                continue
            token = secrets.token_urlsafe(32)
            command.status = DeviceCommand.Status.LEASED
            command.attempts += 1
            command.lease_token_digest = protocol.sha256_hex(token.encode("ascii"))
            command.lease_expires_at = now + timedelta(seconds=settings.DEVICE_COMMAND_LEASE_SECONDS)
            command.save(update_fields=["status", "attempts", "lease_token_digest", "lease_expires_at", "updated_at"])
            record(makerspace, device, "command_leased", command=command,
                   job=job if command.kind in JOB_COMMAND_KINDS else None,
                   label=job if command.kind == "label_print" else None)
            if command.kind == "adapter_job":
                from apps.devices.services_adapter_safety import clear_area_marker
                clear_area_marker(gate)  # one area-clear confirmation covers exactly one job
            payload = {"command_id": command.pk, "kind": command.kind, "lease_token": token,
                       "lease_expires_at": command.lease_expires_at}
            if command.kind == "label_print":
                from apps.devices.services_label_delivery import lease_payload
                payload.update(lease_payload(job))
            else:
                payload.update(printer_job_id=job.pk, external_job_id=job.external_job_id,
                               service_request_id=job.service_request_id)
            return payload
    return None


def _require_ack_target(makerspace, device, command, *, adapter_job, lease_token):
    if command.device_key_version != device.key_version:
        raise NotFound()
    if command.kind == "label_print" and not adapter_job:
        from apps.devices.label_access import locked_batch, require_label_binding

        label = LabelPrintCommand.objects.select_for_update().filter(
            command=command, device=device, makerspace=makerspace).first()
        if label is None:
            raise NotFound()
        if device.kind == Device.Kind.ADAPTER:
            require_label_binding(device, label, check_feature=False)
        # Repeating a completed acknowledgement of an archived batch changes nothing and is still answered.
        done = (command.status == DeviceCommand.Status.ACKNOWLEDGED and label.batch_id is not None
                and _owns_lease(command, lease_token))
        if locked_batch(label, device, check_contents=False) is None and not done:
            raise NotFound()
        return
    kind = "adapter_job" if adapter_job else "printer_job"
    if command.kind != kind:
        raise NotFound()
    job = PrinterJob.objects.select_for_update().filter(
        command=command, device=device, makerspace=makerspace).first()
    if job is None:
        raise NotFound()
    live_target(job, device, require_running=False, conceal=True, check_modules=False)


def _owns_lease(command, lease_token):
    return isinstance(lease_token, str) and bool(command.lease_token_digest) and secrets.compare_digest(
        command.lease_token_digest, protocol.sha256_hex(lease_token.encode("utf-8")))


def require_command_lease(command, lease_token):
    if not _owns_lease(command, lease_token):
        raise PrinterConflict(gettext("Lease token does not own this command."))


def acknowledge(principal, command_id, lease_token=None, *, serializer=None, now=None, gate=None):
    if serializer is not None:
        serializer.validate_storable(serializer.initial_data)
        serializer.is_valid(raise_exception=True)
        lease_token = serializer.validated_data["lease_token"]
    now = now or timezone.now()
    error = None
    with transaction.atomic():
        makerspace, device = locked_device(principal)
        jobs = PrinterJob.objects.filter(
            command_id=command_id, device=device, makerspace=makerspace,
            command__device=device, command__makerspace=makerspace, command__device_key_version=device.key_version)
        candidate = jobs.first()
        if candidate is not None:
            live_target(candidate, device, require_running=False, conceal=True, check_modules=False, lock=False)
            lock_job_parents(device, jobs)
        command = owned_command(device, command_id, conceal_previous_key=True)
        _require_ack_target(makerspace, device, command, adapter_job=gate is not None, lease_token=lease_token)
        if gate is not None:
            gate(makerspace.pk)
        require_command_lease(command, lease_token)
        if command.status == DeviceCommand.Status.ACKNOWLEDGED:
            return command
        if command.status != DeviceCommand.Status.LEASED:
            raise PrinterConflict()
        if gate is None and device.kind == Device.Kind.ADAPTER:
            require_adapters(makerspace.pk)
        job = validate_delivery_target(makerspace, device, command)
        if job is None:
            error = PrinterConflict(gettext("Command target is no longer available."))
        elif expire_lease(makerspace, device, command, now, job=job):
            error = LeaseExpired()
        else:
            command.status = DeviceCommand.Status.ACKNOWLEDGED
            command.acknowledged_at = now
            command.save(update_fields=["status", "acknowledged_at", "updated_at"])
            record(makerspace, device, "command_acknowledged", command=command,
                   job=job if command.kind in JOB_COMMAND_KINDS else None,
                   label=job if command.kind == "label_print" else None)
    # Expiry and cancellation must survive the 410/409 response.
    if error:
        raise error
    return command
