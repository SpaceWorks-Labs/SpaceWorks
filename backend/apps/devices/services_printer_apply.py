"""Two-transaction claim/application boundary; all effects use the existing workflow."""
from django.utils.translation import gettext
import logging

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.audit.services import record as record_audit
from apps.machines.consumable_usage import awaits_staff_price
from apps.devices.errors_printers import PrinterConflict
from apps.devices.models import Device, DeviceCommand, PrinterJob
from apps.devices.principal import DevicePrincipal
from apps.devices.printer_review_notice import notify_parked
from apps.devices.printer_access import (
    auto_applies, authorize_staff, live_target, lock_printer_tenant, locked_device, owned_job, require_running_request,
    scope_printers,
)
from apps.devices.report_replay import (
    DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING, legacy_result, printer_claim_in_binding, target_audits,
)
from apps.devices.serializers_printers import JobConsumptionSerializer, JobSerializer
from apps.devices.services_printer_events import record
from apps.devices.services_printer_reports import claim_result, fingerprint, validate_measurements
from apps.machines import service_workflow_actions as workflow
from apps.machines.models import MachineServiceRequest


logger = logging.getLogger(__name__)
RESULT_ACK_ACTION = "devices.printer_result_acknowledged"


class WorkflowApplicationFailed(Exception):
    pass


def _application_device(principal, actor):
    if actor is None:
        return locked_device(principal)
    makerspace = lock_printer_tenant(principal.makerspace_id)
    device = Device.objects.select_for_update().filter(pk=principal.device_id, makerspace=makerspace).first()
    if device is None:
        raise NotFound()
    return makerspace, device


def _apply(principal, job_id, *, actor=None, waive_material=False):
    with transaction.atomic():
        makerspace, device = _application_device(principal, actor)
        job, command = owned_job(device, job_id, staff_review=actor is not None, conceal_previous_key=actor is None)
        if actor is not None:
            authorize_staff(actor, makerspace.pk, job.machine)
            if not scope_printers(actor, PrinterJob.objects.all()).filter(pk=job.pk).exists():
                raise NotFound()
        else:
            request, machine, binding = live_target(job, device, require_running=False, conceal=True)
        if job.state == "applied":
            return job
        if command.status != "acknowledged" or job.state not in {"reported", "needs_review"} or job.reported_at is None:
            raise PrinterConflict(gettext("No terminal claim is available for application."))
        if actor is not None:
            request, machine, binding = live_target(job, device)
            _require_material_settled(actor, job, request, waive_material)
        else:
            require_running_request(request)
        if actor is None and (job.state != "reported" or not auto_applies(binding)):
            return job
        rows = list(job.consumptions.select_related("machine_consumable").all())
        if any(row.machine_consumable is None or row.machine_consumable.machine_id != machine.pk for row in rows):
            raise ValidationError(gettext("A claimed consumable target is no longer available."))
        consumptions = [{"machine_consumable_id": row.machine_consumable_id, "quantity": row.quantity} for row in rows]
        payload = {"operation_id": job.terminal_operation_id, "external_job_id": job.external_job_id,
                   "outcome": job.outcome, "actual_minutes": job.actual_minutes, "failure_reason": job.failure_reason,
                   "percent_complete": job.percent_complete, "actual_grams": job.actual_grams,
                   "actual_quantity": job.actual_quantity, "consumptions": consumptions}
        if fingerprint(payload) != job.report_sha256:
            raise PrinterConflict(gettext("Stored report integrity check failed."))
        validate_measurements(request, machine, payload)
        kwargs = {"actual_minutes": job.actual_minutes, "consumptions": consumptions}
        if job.actual_quantity is not None:
            kwargs["actual_quantity"] = job.actual_quantity
        if job.actual_grams is not None:
            kwargs["actual_grams"] = job.actual_grams
        # Workflow, applied marker and provenance share one rollback boundary. Admission failures remain refusals.
        try:
            if job.outcome == "completed":
                # The requester's completed notice is an owner self-notice (C3): the device
                # binding is recorded as initiator only, so actor=None still delivers once.
                initiator = f"user:{actor.pk}" if actor is not None else f"device:{binding.pk}"
                workflow.complete(request, actor, initiator=initiator, **kwargs)
            else:
                workflow.fail(request, actor, reason=job.failure_reason, percent_complete=job.percent_complete, **kwargs)
            job.state = "applied"
            job.applied_at = timezone.now()
            job.processed_by = actor
            job.save(update_fields=["state", "applied_at", "processed_by"])
            record(makerspace, device, "printer_result_applied", actor=actor, job=job, command=command, outcome=job.outcome)
            return job
        except Exception as exc:
            raise WorkflowApplicationFailed() from exc


def _require_material_settled(actor, job, request, waive):
    """A member's priced material report is billed (record it first) or consciously not charged."""
    if job.outcome != "completed" or not awaits_staff_price(request):
        return
    if not waive:
        raise PrinterConflict(gettext(
            "Record the member's reported material on the job first, or apply without charging for it."))
    record_audit(actor, "machine_service.reported_material_waived", makerspace=request.makerspace, target=request,
                 meta={"job_id": str(job.pk)})


def apply_report(principal, job_id, *, actor=None, waive_material=False, tell_staff=True):
    """`tell_staff=False` is for a caller that sends its own review notice."""
    try:
        return _apply(principal, job_id, actor=actor, waive_material=waive_material)
    except WorkflowApplicationFailed as failure:
        logger.warning("Printer workflow application failed", extra={
            "exception_class": type(failure.__cause__).__name__,
            "printer_job_id": str(job_id), "device_id": str(principal.device_id),
            "error_code": "workflow_application_failed",
        })
        # This transaction cannot roll back the committed claim; no traceback/report is logged.
        with transaction.atomic():
            makerspace, device = _application_device(principal, actor)
            job, command = owned_job(device, job_id, staff_review=actor is not None, conceal_previous_key=actor is None)
            if actor is not None:
                authorize_staff(actor, makerspace.pk, job.machine)
                if not scope_printers(actor, PrinterJob.objects.all()).filter(pk=job.pk).exists():
                    raise NotFound()
            else:
                live_target(job, device, require_running=False, conceal=True)
            if job.state == "applied":
                return job
            newly_parked = job.state != "needs_review"
            job.state = "needs_review"
            job.save(update_fields=["state"])
            command.last_error_code = "workflow_application_failed"
            command.save(update_fields=["last_error_code", "updated_at"])
            record(makerspace, device, "printer_result_needs_review", actor=actor, job=job, command=command,
                   outcome="workflow_application_failed")
            # A staff member applying it sees the answer; an unattended report has nobody watching.
            if tell_staff and newly_parked and actor is None:
                notify_parked(makerspace, job)
            return job


def report_result(principal, job_id, data, *, hold=False):
    """Apply an internal claim, or use ``hold`` to force staff review regardless of binding policy."""
    job, _claimed = claim_result(principal, job_id, data, hold=hold)
    # Signed reports use report_result_acknowledgement for the legacy replay rule.
    if job.state == "reported":
        return apply_report(principal, job_id)
    return job


def report_result_acknowledgement(principal, job_id, data):
    claim_result(principal, job_id, data, pending_ack=DIRECT_ACK_PENDING)
    # Keep the durable claim separate. Serialize first acknowledgement creation
    # with effect application and staff approval under the existing job locks.
    with transaction.atomic():
        makerspace, device = locked_device(principal)
        job, command = owned_job(device, job_id, conceal_previous_key=True)
        request, _machine, binding = live_target(job, device, require_running=False, conceal=True)
        if not printer_claim_in_binding(job, binding):
            raise NotFound()
        if command.status != DeviceCommand.Status.ACKNOWLEDGED or job.state == PrinterJob.State.CANCELLED:
            raise PrinterConflict(gettext("Result requires an acknowledged command."))
        audits = target_audits(job)
        receipt = audits.filter(action=RESULT_ACK_ACTION).order_by("pk").values_list("meta", flat=True).first()
        if receipt is not None:
            return _direct_acknowledgement(job, **receipt)

        if not audits.filter(action__in=(DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING)).exists():
            return _legacy_acknowledgement(job, audits)

        can_apply = (job.state == PrinterJob.State.REPORTED and request.status == MachineServiceRequest.Status.IN_PROGRESS
                     and auto_applies(binding))
        if can_apply:
            try:
                job = apply_report(principal, job_id)
            except (PrinterConflict, ValidationError):
                # Staff may have unlinked a measurement target since the claim committed.
                pass
        acknowledgement = _direct_acknowledgement(job)
        if job.processed_by_id is not None:
            acknowledgement = _legacy_acknowledgement(job, audits)
        record_audit(None, RESULT_ACK_ACTION, makerspace=makerspace, target=job,
                     meta={field: acknowledgement[field] for field in ("state", "applied_at", "processed_by")})
        return acknowledgement


def _legacy_acknowledgement(job, audits):
    state, applied_at = legacy_result(job, audits)
    timestamp = JobSerializer().fields["applied_at"].to_representation(applied_at) if applied_at else None
    return _direct_acknowledgement(job, state=state, applied_at=timestamp, processed_by=None)


def _direct_acknowledgement(job, **fields):
    serializer = JobSerializer(job)
    serializer.fields.pop("consumptions")
    acknowledgement = serializer.data
    acknowledgement.update(fields)
    claims = JobConsumptionSerializer(job.consumptions.order_by("pk"), many=True).data
    acknowledgement["consumptions"] = [
        {**claim, "machine_consumable": claim["machine_consumable_id_snapshot"]} for claim in claims
    ]
    # A replay must have the field order of a fresh serialization, byte for byte.
    return {name: acknowledgement[name] for name in JobSerializer.Meta.fields}


def approve_report(actor, job_id, *, waive_material=False):
    job = scope_printers(actor, PrinterJob.objects.all()).filter(pk=job_id).first()
    if job is None:
        raise NotFound()
    authorize_staff(actor, job.makerspace_id, job.machine)
    device = Device.objects.filter(pk=job.device_id, makerspace_id=job.makerspace_id).first()
    if device is None:
        raise NotFound()
    return apply_report(DevicePrincipal.from_device(device), job_id, actor=actor, waive_material=waive_material)
