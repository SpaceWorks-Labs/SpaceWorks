"""Adapter job dispatch and file fetch use the printer claim and machine-service workflow."""
import uuid
from decimal import Decimal

from django.core.exceptions import ValidationError as ModelValidationError
from django.db import IntegrityError, transaction
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_domain_parent
from apps.devices import services_commands as delivery
from apps.devices.adapter_access import adapter_device, authorize_staff, require_adapters, scoped_binding
from apps.devices.adapters.caps.job_dispatch import ACK, PROGRESS, REPORT
from apps.devices.errors_printers import LeaseExpired, PrinterConflict, PrinterReportReplayConflict
from apps.devices.models import AdapterBinding, Device, DeviceCommand, PrinterJob
from apps.devices.member_scope import request_in_scope
from apps.devices.printer_access import live_target, lock_printer_tenant, owned_job
from apps.devices.report_replay import binding_generation, intent_sha256, legacy_result, target_audits, validation_before_lookup
from apps.devices.services_adapter_core import AdapterError, check, check_storable, superseded
from apps.devices.services_locks import signed_read_admission
from apps.devices.services_printer_apply import apply_report
from apps.devices.services_printer_events import record
from apps.devices.services_printer_reports import claim_result, require_result_command, telemetry
from apps.devices.stop_commands import SUPERSEDED
from apps.devices.stop_marks import NOT_SENT, refuse_stale_start
from apps.devices.tagout_hold import TAGGED_OUT, held_out
from apps.machines.models import Machine, MachineServiceRequest

KIND = "adapter_job"
PENDING = "pending-"
TWO = Decimal("0.01")
REPORT_ACK = "devices.adapter_job_report_acknowledged"


def create_job(actor, binding_id, service_request_id, *, after_stop=NOT_SENT):
    """Staff dispatch an in-progress request, assigned to the bound machine, to its adapter (audited, scoped)."""
    binding = scoped_binding(actor, binding_id)
    if binding.machine_id is None or "job.dispatch" not in binding.capabilities or not binding.enabled:
        raise AdapterError("capability_missing", "This binding does not serve job dispatch.", status_code=409)
    try:
        with transaction.atomic():
            makerspace = lock_printer_tenant(binding.makerspace_id)
            device = Device.objects.select_for_update().get(pk=binding.device_id, makerspace=makerspace)
            request = lock_domain_parent((makerspace.pk,), MachineServiceRequest.objects.filter(pk=service_request_id),
                                         role="lock_only", pii_tenants=()).first()
            if (request is None or request.status != MachineServiceRequest.Status.IN_PROGRESS
                    or request.assigned_machine_id != binding.machine_id
                    or not request_in_scope(actor, request)):  # decision 2240: another unit's job reads as none
                raise ValidationError(gettext("An in-progress request assigned to this machine is required."))
            machine = lock_domain_parent((makerspace.pk,), Machine.objects.filter(pk=binding.machine_id, is_active=True),
                                         role="lock_only", pii_tenants=()).first()
            if machine is None or device.status != Device.Status.ACTIVE or device.kind != Device.Kind.ADAPTER:
                raise AdapterError("adapter_unavailable", "The adapter or machine is not available.", status_code=409)
            binding = AdapterBinding.objects.select_for_update().filter(
                pk=binding.pk, makerspace=makerspace, device=device, machine=machine, enabled=True,
                target_type=AdapterBinding.TargetType.MACHINE, capabilities__contains=["job.dispatch"],
            ).first()
            if binding is None:
                raise NotFound()
            authorize_staff(actor, makerspace.pk, machine)
            refuse_stale_start(actor, makerspace.pk, after_stop, machine_id=machine.pk)
            command = DeviceCommand.objects.create(
                makerspace=makerspace, device=device, kind=KIND, device_key_version=device.key_version, created_by=actor)
            job = PrinterJob.objects.create(
                command=command, makerspace=makerspace, device=device, machine=machine, service_request=request,
                machine_id_snapshot=machine.pk, machine_name=machine.name, service_request_id_snapshot=request.pk,
                service_request_name=f"Request {request.pk}", external_job_id=f"{PENDING}{uuid.uuid4().hex}")
            record(makerspace, device, "printer_job_created", actor=actor, job=job, command=command,
                   binding_scope=binding_generation(binding, device.key_version))
            from apps.devices.services_adapter_webhook import wake
            wake(device, "job.queued", binding_id=binding.pk, capability="job.dispatch")
            return job
    except IntegrityError as exc:
        raise AdapterError("job_exists", "This request already has a live dispatched job.", status_code=409) from exc


def _own_job(principal, job_id, *, device=None):
    """Lock a job and verify its adapter, credential and target."""
    device = device or adapter_device(principal, lock=True)
    job, command = owned_job(device, job_id, conceal_previous_key=True)
    if command.kind != KIND:
        raise NotFound()
    live_target(job, device, require_running=False, conceal=True)
    if command.status == DeviceCommand.Status.CANCELLED and command.last_error_code in (SUPERSEDED, TAGGED_OUT):
        raise superseded()
    return device, job, command


@transaction.atomic
def lease(principal):
    """The next dispatchable job for this adapter (area-clear gate and bounded attempts live in the delivery)."""
    require_adapters(principal.makerspace_id)
    adapter_device(principal)
    payload = delivery.lease_command(principal, kinds=(KIND,), gate=require_adapters)
    if payload is None:
        return {"job": None}
    job = PrinterJob.objects.select_related("service_request").get(pk=payload["printer_job_id"])
    return {"job": {
        "job_id": str(job.pk), "lease_token": payload["lease_token"],
        "lease_expires_at": int(payload["lease_expires_at"].timestamp()),
        "binding_id": str(AdapterBinding.objects.filter(device_id=job.device_id, machine_id=job.machine_id,
                                                        enabled=True).values_list("pk", flat=True).first() or ""),
        "machine_id": job.machine_id, "service_request_id": job.service_request_id,
        "has_files": job.service_request.files.filter(attached_at__isnull=False).exists() if job.service_request else False}}


def acknowledge(principal, job_id, body):
    """Ack the lease and bind the vendor's own job id (``external_job_id``) to the run; idempotent."""
    check(ACK, body, label="job ack")
    wanted = body["external_job_id"]
    if wanted.startswith(PENDING):
        raise AdapterError("external_job_id_reserved", "External job ids may not start with 'pending-'.", status_code=400)
    require_adapters(principal.makerspace_id)
    error = None
    with transaction.atomic():
        lock_printer_tenant(principal.makerspace_id)
        _device, job, command = _own_job(principal, job_id)
        delivery.require_command_lease(command, body["lease_token"])
        if command.status == DeviceCommand.Status.ACKNOWLEDGED and not job.external_job_id.startswith(PENDING):
            if wanted != job.external_job_id:
                raise AdapterError("external_job_mismatch", "The job is already bound to another external id.",
                                   status_code=409)
            return {"job_id": str(job_id), "status": "acknowledged"}
        try:
            delivery.acknowledge(principal, command.pk, body["lease_token"], gate=require_adapters)
        except (LeaseExpired, PrinterConflict) as exc:
            error = exc
        if error is None and job.external_job_id.startswith(PENDING):
            try:
                with transaction.atomic():
                    job.external_job_id = wanted
                    job.save(update_fields=["external_job_id"])
            except IntegrityError:
                # Preserve the lease ACK and its audit so the adapter can retry with another ID.
                error = AdapterError("external_job_in_use", "That external job id is already used.", status_code=409)
        elif error is None and job.external_job_id != wanted:
            error = AdapterError("external_job_mismatch", "The job is already bound to another external id.",
                                 status_code=409)
    if error:
        raise error
    return {"job_id": str(job_id), "status": "acknowledged"}


def progress(principal, job_id, body):
    check(PROGRESS, body, label="job progress")
    with transaction.atomic():
        lock_printer_tenant(principal.makerspace_id)
        _device, job, _command = _own_job(principal, job_id)
        percent = int(body.get("progress_percent", job.progress_percent or 0))
        telemetry(principal, job_id, {"external_job_id": job.external_job_id, "telemetry_state": "running", "progress_percent": percent})
    return {"job_id": str(job_id), "result": "stored"}


def _money(value):
    return None if value is None else Decimal(str(value)).quantize(TWO)


def _result(job, body):
    """The adapter's report in the printer protocol's strict shape; measured values only, never money."""
    failed = body["outcome"] == "failed"
    return {
        "operation_id": body["operation_id"], "external_job_id": job.external_job_id, "outcome": body["outcome"],
        "actual_minutes": body["actual_minutes"],
        "consumptions": [{"machine_consumable_id": row["machine_consumable_id"], "quantity": _money(row["quantity"])}
                         for row in body["consumptions"]],
        "failure_reason": (body.get("failure_reason") or body.get("error_code") or "failed") if failed else "",
        "percent_complete": (body.get("percent_complete") or 0) if failed else None,
        "actual_grams": _money(body.get("actual_grams")), "actual_quantity": _money(body.get("actual_quantity"))}


def _record_profile(principal, job, entries, *, validate_only=False):
    """Decision 341: measured use by the type's profile key, recorded BEFORE the report applies so an
    auto-applied completion prices it. Measurements only; the device is provenance, never the actor."""
    if not entries or job.service_request_id is None:
        return
    from apps.machines.consumable_usage import record_actuals, validate_actuals
    try:
        request = job.service_request
        if validate_only:
            validate_actuals(request, entries, source="adapter")
        else:
            record_actuals(request, None, entries, source="adapter", device_ref=str(principal.device_id))
    except ValidationError as exc:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        first = lambda value: value[0] if isinstance(value, list) and value else value  # noqa: E731
        code = str(first(detail.get("code")) or "invalid_profile_consumption")
        message = first(detail.get("consumables")) or "Invalid profile consumption."
        raise AdapterError(code if code in _PROFILE_CODES else "invalid_profile_consumption", str(message),
                           status_code=409 if code == "consumable_already_recorded" else 400) from exc


_PROFILE_CODES = {"unknown_consumable_key", "consumable_already_recorded", "consumable_recorder_not_allowed"}


def report(principal, job_id, body):
    """Commit the printer claim, profile usage and first acknowledgement together."""

    def validate_storable():
        check_storable(REPORT, body, label="job report")
    validate_storable()
    with transaction.atomic(), validation_before_lookup(lambda: check(REPORT, body, label="job report")) as require_valid:
        device = adapter_device(principal, lock=True, mapped_write=True)
        job, command = owned_job(device, job_id, conceal_previous_key=True)
        live_target(job, device, require_running=False, conceal=True)
        if command.kind != KIND:
            raise NotFound()
        if job.external_job_id.startswith(PENDING):
            require_valid()
            raise AdapterError("job_not_acknowledged", "Acknowledge the job before reporting it.", status_code=409)
        try:
            require_result_command(job, command)
        except PrinterConflict:
            require_valid()
            raise
        entries = body.get("profile_consumptions", []) if isinstance(body, dict) else []
        intent = intent_sha256({**body, "profile_consumptions": entries} if isinstance(body, dict) else body)
        audits = target_audits(job)
        def replay_ack(claim):
            receipt = target_audits(claim).filter(action=REPORT_ACK).order_by("pk").values_list("meta", flat=True).first()
            if receipt is not None:
                if receipt["intent_sha256"] != intent:
                    raise PrinterReportReplayConflict(gettext("Terminal report is immutable."))
                acknowledgement = receipt["acknowledgement"]
                return {key: acknowledgement[key] for key in ("job_id", "state", "operation_id")}
            return None

        def prepare(replaying):
            try:
                require_valid()
            except AdapterError as exc:
                if replaying:
                    raise PrinterReportReplayConflict(gettext("Terminal report is immutable.")) from exc
                raise
            return _result(job, body)

        completed = isinstance(body, dict) and body.get("outcome") == "completed"
        job, fresh = claim_result(
            principal, job_id, body, hold=not completed, prepare=prepare, replay_ack=replay_ack,
            validate_extra=lambda target: _record_profile(principal, target, entries, validate_only=True),
            validate_storable=validate_storable)
        if not fresh:
            return job.adapter_acknowledgement or _replay_legacy_report(job, body, entries, audits)

        _record_profile(principal, job, entries)
        if job.state == PrinterJob.State.REPORTED:
            job = apply_report(principal, job_id, tell_staff=False)
        reply = {"job_id": str(job.pk), "state": job.state, "operation_id": body["operation_id"]}
        audit.record(None, REPORT_ACK, makerspace=device.makerspace, target=job,
                     meta={"intent_sha256": intent, "acknowledgement": reply})
        if job.state == PrinterJob.State.NEEDS_REVIEW:
            from apps.devices.adapter_notifications import notify_job_review
            notify_job_review(job, body["outcome"])
        return reply


def _replay_legacy_report(job, body, entries, audits):
    from apps.machines.consumable_profiles import parse_quantity

    # HEAD wrote profile use before claiming the report. Retained rows can
    # corroborate submitted entries, but a rejected report may have left extra rows.
    usage = job.service_request.profile_usage.filter(
        makerspace_id=job.makerspace_id, phase="actual", source="adapter", device_ref=str(job.device_id),
        created_at__range=(job.created_at, job.reported_at))
    rows = {row.key: row for row in usage}
    try:
        submitted = {
            entry["key"]: (parse_quantity(entry["quantity"], rows[entry["key"]].unit),
                           {name: value.strip() for name, value in entry.get("attributes", {}).items()})
            for entry in entries
        }
    except (KeyError, ModelValidationError) as exc:
        raise PrinterReportReplayConflict(gettext("Terminal report is immutable.")) from exc
    if len(submitted) != len(entries) or any(
            values != (rows[key].quantity, rows[key].attributes) for key, values in submitted.items()):
        raise PrinterReportReplayConflict(gettext("Terminal report is immutable."))
    return {"job_id": str(job.pk), "state": legacy_result(job, audits)[0], "operation_id": body["operation_id"]}


def files(principal, job_id):
    """Short-lived signed URLs for the job's attached files; only while this adapter holds the acknowledged job."""
    from apps.machines.service_storage import presigned_job_file_url
    from apps.evidence.storage import StorageUnavailable
    with signed_read_admission(principal, gate=require_adapters, source_guard=True, writes=True) as device:
        _, job, command = _own_job(principal, job_id, device=device)
        if held_out(job.machine_id): raise superseded()  # noqa: E701 - no file for a tagged-out machine
        if command.status != DeviceCommand.Status.ACKNOWLEDGED or job.state != PrinterJob.State.AWAITING:
            raise AdapterError("job_not_active", "Files are served only for a live, acknowledged job.", status_code=409)
        live_target(job, device)
        rows = list(job.service_request.files.filter(attached_at__isnull=False).exclude(
            kind__in=("estimate", "preview", "screenshot")).order_by("created_at"))
        try:
            out = [{"file_id": row.pk, "name": row.original_filename, "content_type": row.content_type,
                    "size_bytes": row.size_bytes, "kind": row.kind, "url": presigned_job_file_url(row)}
                   for row in rows]
        except StorageUnavailable as exc:
            raise AdapterError("storage_unavailable", "File storage is unavailable; retry.", status_code=503) from exc
        audit.record(None, "devices.adapter_job_file_fetched", makerspace=device.makerspace, target=job, meta={
            "device_id": str(device.pk), "job_id": str(job.pk), "files": [row.pk for row in rows]})
        return {"job_id": str(job_id), "files": out}
