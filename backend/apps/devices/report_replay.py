"""Decision order for signed device reports under ``/api/v1``.

C1 checks the credential, route, current binding and machine under lock before
any receipt lookup. C2 admits the target, checks the current key, then validates fresh
claims. C3 preserves the first acknowledgement and conceals unavailable parents.
C4 tracks each pending effect independently of the claim writer. C5 locks effect
targets before deciding. C6 reconstructs acknowledgements from retained history. C7 declares
the route outcomes in OpenAPI. C8 (Rule V) fixes the full decision order.

signed auth → route-specific HEAD input diagnostics and feature gates →
V1 target admission → current-scope receipt → V2 fresh validation →
out-of-scope concealed refusal → effects.

Recheck the feature gate under the tenant lock before any domain access.
V1 admits only the addressed target under the current credential and live binding generation.
An unavailable target returns HEAD's unknown-target response for the submitted body.
Input diagnostics that HEAD returned before lookup take precedence on a miss.
A matching receipt can replay after the target and its current scope are proven.
On a miss, V2 runs the full read-only effect validation with its native errors
before checking any wider run, live-job or operation reservation. The same
decision applies after a savepoint rollback.
For a batch, resolve current-scope receipts and validate fresh input for every item
in phase 1. Check wider reservations for every fresh item in phase 2, then write effects.

Class S checks storable text at the input boundary after transport admission,
before the report uses any submitted value for target or receipt lookup. The check covers
object keys and nested values, uses declared field limits, and also precedes receipt
lookups after rollback. Reserved and unused keys get the same storage validation error.

C2 rule R applies ``normalize_run_id`` to every signed result that takes an
``external_job_id``. It uses the serializer's scalar coercion, trimming and
length limit. For storage-safe but malformed IDs, ``None`` uses the existing target
fallback so the current terminal claim can still be checked. Class I treats stale
and missing explicit integration terminal IDs as the same missing target under the
request lock. On an admitted run, a start with its terminal key returns printer_conflict
before start-receipt or start-body validation, even without a start acknowledgement.

The adapter usage session ID is an observation snapshot. A label binding targets
a space or machine type. Offline door bindings have no machine. Only a
valid fresh result for an acknowledged pending label with an unavailable batch
produces ``410 label_gone``.
The same scope checks apply during recovery. Constraint conflicts without proven
scope are concealed. Transport nonce rejection precedes report admission.

A legacy direct printer claim without a proven device outcome is ambiguous:
the first call may have returned successfully or stopped after committing the
claim. Matching device retries return ``reported`` without domain writes or
workflow application. Staff can find it in ``PrinterJobListView`` and recover it
via ``POST /api/v1/admin/printer-jobs/<pk>/apply`` (``PrinterJobApplyView``).

C5 lock order for mapped writes is source gate, shared PII advisory fence,
then makerspace and domain rows. Integration, direct printer and adapter job
reports use ``lock_printer_tenant``. Adapter session start and stop take the same
fence before their makerspace lock via ``adapter_device``. Label results, adapter
usage, offline reconciliation and their receipt recovery write no mapped PII.
The transport nonce has its own transaction without mapped PII writes.

The signed route matrix in report_route_order includes effect-free reads and routes without a
business receipt. Recovery keeps the same target and scope locks and repeats
the same decision after rollback. See the route-specific OpenAPI responses.
"""

from contextlib import contextmanager
import hashlib
import json

from django.db.models import Q
from django.http import Http404
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.audit.models import AuditLog
from apps.devices.models import DeviceEvent, PrinterJob
from apps.devices.report_route_order import SIGNED_ROUTE_ORDER as SIGNED_ROUTE_ORDER  # noqa: F401
from apps.devices.serializers_printers import JobConsumptionSerializer, JobSerializer, ResultSerializer
from apps.makerspaces.guards import SurfaceOff

DIRECT_ACK_PENDING = "devices.printer_result_ack_pending"
INTEGRATION_ACK_PENDING = "devices.integration_result_ack_pending"
ACK_FIELDS = ("state", "telemetry_state",
              "progress_percent", "telemetry_at", "terminal_operation_id", "outcome", "actual_minutes",
              "percent_complete", "actual_grams", "actual_quantity", "reported_at", "applied_at", "created_at", "review_reason")


@contextmanager
def validation_before_lookup(validate, *, admission_errors=(), validate_on_surface_off=False):
    """Keep HEAD diagnostics on a lookup miss and allow admitted receipts to replay."""
    failure = None
    try:
        validate()
    except APIException as exc:
        failure = exc

    def require_valid():
        if failure is not None:
            raise failure

    try:
        yield require_valid
    except SurfaceOff:
        if validate_on_surface_off:
            require_valid()
        raise
    except (Http404, NotFound, *admission_errors):
        require_valid()
        raise


def resolve_report_replay(*, current, replay, validate, reserved, recovering=False, recheck_on=(), refusal=NotFound):
    """Resolve a report under its admitted target locks, including after a rolled-back insert.

    The current lookup may establish scope only. The wider reservation cannot affect
    a fresh body error. Recovery repeats the same decision with a fresh receipt read.
    """
    receipt = current(recovering)
    if receipt is not None:
        return True, replay(receipt)
    try:
        payload = validate()
    except recheck_on:
        if not recovering:
            receipt = current(True)
            if receipt is not None:
                return True, replay(receipt)
        raise
    if recovering or reserved():
        raise refusal()
    return False, payload


def scoped_receipt(rows, rechecking):
    # A failed insert (or validation) can race with a receipt becoming visible.
    return next(iter(rows[:1]), None) if rechecking else rows.first()


def receipt_key_matches(device, version=None, *, recorded_at=None):
    if version is not None:
        return version == device.key_version
    if device.key_version == 1:
        return True
    # Older receipts can use server-owned receipt time, never a device observation time.
    return recorded_at is not None and DeviceEvent.objects.filter(
        makerspace_id=device.makerspace_id, device=device, device_key_version=device.key_version,
        event_type__in=(DeviceEvent.EventType.ENROLLED, DeviceEvent.EventType.ROTATED), created_at__lte=recorded_at,
    ).exists()


def normalize_run_id(raw) -> str | None:
    """Resolve a queryable run ID without surfacing body errors during admission."""
    try:
        return ResultSerializer().fields["external_job_id"].run_validation(raw)
    except ValidationError:
        return None


def intent_sha256(payload):
    return hashlib.sha256(json.dumps(payload, default=str, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def target_audits(target):
    return AuditLog.objects.filter(
        makerspace_id=target.makerspace_id, target_type=target._meta.label_lower, target_id=str(target.pk),
    )


def binding_scope(binding):
    return intent_sha256({"binding": str(binding.pk)})


def binding_generation(binding, key_version):
    return intent_sha256({"binding": str(binding.pk), "created_at": binding.created_at, "key_version": key_version})


def job_generation_scopes(device, jobs):
    """First recorded generation per device-owned job, in one tenant-pinned query."""
    ids = [str(job.pk) for job in jobs]
    if not ids:
        return {}
    rows = AuditLog.objects.filter(
        makerspace_id=device.makerspace_id, target_type=PrinterJob._meta.label_lower, target_id__in=ids,
        action="devices.printer_job_created",
    ).order_by("target_id", "pk").distinct("target_id").values_list("target_id", "meta__binding_scope")
    return dict(rows)


def require_job_generation(job, device, binding):
    if job.created_at < binding.created_at:
        raise NotFound()
    # Older jobs lack a marker. Their server creation time and unique device/machine
    # binding establish the generation, alongside the command's credential check.
    scope = target_audits(job).filter(action="devices.printer_job_created").order_by("pk").values_list(
        "meta__binding_scope", flat=True).first()
    if scope is not None and scope != binding_generation(binding, device.key_version):
        raise NotFound()


def printer_claim_in_binding(job, binding):
    if job.reported_at is None:
        return False
    scope = target_audits(job).filter(action="devices.printer_result_claimed", actor__isnull=True).order_by(
        "pk").values_list("meta__binding_scope", flat=True).first()
    return scope == binding_scope(binding) if scope is not None else job.reported_at >= binding.created_at


def terminal_key_matches(job, binding, operation_id):
    return (operation_id is not None and job.terminal_operation_id == operation_id
            and printer_claim_in_binding(job, binding))


def legacy_result(job, audits):
    """Recover the first proven device outcome from retained, device-authored history."""
    proof = audits.filter(actor__isnull=True, meta__device_id=str(job.device_id)).filter(
        Q(action="devices.printer_result_applied")
        | Q(action="devices.printer_result_needs_review",
            meta__outcome__in=("manual_approval", "workflow_application_failed"))
    ).order_by("pk").first()
    if proof is None:
        return PrinterJob.State.REPORTED, None
    if proof.action == "devices.printer_result_applied":
        return PrinterJob.State.APPLIED, job.applied_at or proof.created_at
    return PrinterJob.State.NEEDS_REVIEW, None


def close_locked_session(job):
    from apps.machines.models import MachineSession
    from apps.machines.sessions_device import _close

    # PostgreSQL rechecks the open predicate after waiting for a staff stop.
    session = MachineSession.objects.select_for_update().filter(
        service_request_id=job.service_request_id, source=MachineSession.Source.DEVICE,
        ended_at__isnull=True).first()
    if session is not None:
        return _close(job)
    return None


def _job_fields(job, names):
    serializer = JobSerializer(job)
    for name in serializer.fields.keys() - set(names):
        serializer.fields.pop(name)
    return dict(serializer.data)


def integration_ack_fields(job, event, *, state=None, recorded_at=None):
    data = _job_fields(job, ACK_FIELDS)
    reconstruct_start = event == "started" and (state is not None or job.state != PrinterJob.State.AWAITING)
    if reconstruct_start:
        # Recover the start fields even if a terminal claim has since landed.
        data.update(state="awaiting", terminal_operation_id=None, outcome="", actual_minutes=None, percent_complete=None,
                    actual_grams=None, actual_quantity=None, reported_at=None, review_reason="")
    elif state is not None:
        data["state"] = state
    if ((recorded_at is None and reconstruct_start)
            or (recorded_at is not None and job.telemetry_at is not None and job.telemetry_at > recorded_at)):
        data.update(telemetry_state="", progress_percent=None, telemetry_at=None)
    if data["state"] != "applied":
        data["applied_at"] = None
    if data["state"] != "needs_review":
        data["review_reason"] = ""
    return data


def report_acknowledgement(job, event):
    # JSONB may reorder acknowledgement fields. Restore the original response order.
    # Acknowledgements stored before review_reason existed do not hold it.
    data = {"review_reason": "", **job.integration_acknowledgement}
    data = {name: data[name] for name in ACK_FIELDS}
    data.update(_job_fields(job, ("id", "command", "makerspace", "device", "machine", "service_request",
                                  "machine_name", "service_request_name", "external_job_id")))
    data["processed_by"] = job.processed_by_id if data["state"] == "applied" else None
    data["failure_reason"] = job.failure_reason if event == "failed" else ""
    data["consumptions"] = []
    if event != "started":
        claims = JobConsumptionSerializer(job.consumptions.order_by("pk"), many=True).data
        data["consumptions"] = [
            {**claim, "machine_consumable": claim["machine_consumable_id_snapshot"]} for claim in claims
        ]
    return {name: data[name] for name in JobSerializer.Meta.fields}
