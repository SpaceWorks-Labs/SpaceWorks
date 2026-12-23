"""Durable claim precedes any workflow effect; identical reports share one claim."""
from django.db import IntegrityError, connection, transaction
from django.utils import timezone
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.fields import UUIDField

from apps.audit.services import record as record_audit
from apps.devices.errors_printers import PrinterConflict, PrinterReportReplayConflict
from apps.devices.models import DeviceCommand, PrinterJob, PrinterJobConsumption
from apps.devices.printer_access import (
    auto_applies, current_job_in_binding, live_target, locked_device, owned_job, require_running_request,
)
from apps.devices.report_replay import (
    binding_scope, intent_sha256, normalize_run_id, printer_claim_in_binding,
    resolve_report_replay, terminal_key_matches, validation_before_lookup,
)
from apps.devices.serializers_printers import ResultSerializer, TelemetrySerializer
from apps.devices.services_printer_events import record
from apps.machines.consumable_usage import awaits_staff_price
from apps.machines.models import MachineConsumable


def fingerprint(payload):
    canonical = dict(payload)
    canonical["consumptions"] = sorted(canonical["consumptions"], key=lambda row: row["machine_consumable_id"])
    return intent_sha256(canonical)


def validate_measurements(request, machine, payload):
    grams, quantity = payload["actual_grams"], payload["actual_quantity"]
    if request.run_consumable_pool_id:
        # The workflow supports one pool reconciliation plus separate MachineConsumable inputs.
        weight = request.metering_unit == "weight"
        if (grams is None if weight else quantity is None) or (quantity is not None if weight else grams is not None):
            raise ValidationError(gettext("Supply the actual measurement matching the reserved pool's metering unit."))
    elif grams is not None or quantity is not None:
        raise ValidationError(gettext("This request has no reserved consumable pool to reconcile."))
    ids = [row["machine_consumable_id"] for row in payload["consumptions"]]
    consumables = {row.pk: row for row in MachineConsumable.objects.select_for_update().filter(pk__in=ids, machine=machine).order_by("pk")}
    if set(consumables) != set(ids):
        raise ValidationError(gettext("Every consumption must belong to the assigned machine."))
    for item in payload["consumptions"]:
        row = consumables[item["machine_consumable_id"]]
        if row.measurement == "count" and item["quantity"] != item["quantity"].to_integral_value():
            raise ValidationError(gettext("Count consumption must be a whole number."))
    return consumables


def require_result_command(job, command):
    if command.status != DeviceCommand.Status.ACKNOWLEDGED or job.state == PrinterJob.State.CANCELLED:
        raise PrinterConflict(gettext("Result requires an acknowledged command."))


def report_operation_id(data):
    try:
        return UUIDField().run_validation(data.get("operation_id")) if isinstance(data, dict) else None
    except ValidationError:
        return None  # Other malformed identities are reported by the full serializer for fresh reports.


def claim_result(principal, job_id, data, *, hold=False, pending_ack=None, prepare=None, replay_ack=None,
                 validate_extra=None, validate_storable=None):
    """Claim measured results, optionally marking a route's first acknowledgement as pending."""
    if validate_storable is None:
        def validate_storable():
            ResultSerializer().validate_storable(data)
        validate_storable()
    serializer = ResultSerializer(data=data)

    def validate_body():
        if prepare is None:
            serializer.is_valid(raise_exception=True)

    with transaction.atomic(), validation_before_lookup(
        validate_body, admission_errors=(PermissionDenied,),
    ) as require_valid:
        makerspace, device = locked_device(principal)
        job, command = owned_job(device, job_id, conceal_previous_key=True)
        request, machine, binding = live_target(job, device, require_running=False, conceal=True)
        external = normalize_run_id(data.get("external_job_id")) if prepare is None and isinstance(data, dict) else None
        wrong_run = external is not None and external != job.external_job_id
        operation_id = report_operation_id(data)

        def current(rechecking):
            if wrong_run:
                return None
            if rechecking:
                job.refresh_from_db()
            if terminal_key_matches(job, binding, operation_id):
                return job
            return None

        def replay(receipt):
            require_result_command(receipt, command)
            if replay_ack is not None:
                receipt.adapter_acknowledgement = replay_ack(receipt)
                if receipt.adapter_acknowledgement is not None:
                    return receipt
            serializer = ResultSerializer(data=prepare(True) if prepare else data)
            # Retained claims can predate the fresh report's consumable limit.
            serializer.fields["consumptions"].max_length = None
            try:
                payload = serializer.to_internal_value(serializer.initial_data)
            except ValidationError as exc:
                raise PrinterReportReplayConflict(gettext("Terminal report is immutable.")) from exc
            if receipt.report_sha256 != fingerprint(payload):
                raise PrinterReportReplayConflict(gettext("Terminal report is immutable."))
            return receipt

        def validate():
            require_valid()
            require_result_command(job, command)
            if job.reported_at is None:
                if job.state != PrinterJob.State.AWAITING:
                    raise PrinterConflict()
                require_running_request(request)
            if wrong_run:
                raise PrinterConflict(gettext("External job identity does not match."))
            fresh = ResultSerializer(data=prepare(False)) if prepare else serializer
            # Adapter profile checks preceded printer measurement validation in the original report path.
            if validate_extra is not None:
                validate_extra(job)
            fresh.is_valid(raise_exception=True)
            payload = fresh.validated_data
            if payload["external_job_id"] != job.external_job_id:
                raise PrinterConflict(gettext("External job identity does not match."))
            if job.reported_at is not None:
                raise PrinterReportReplayConflict(gettext("Terminal report is immutable."))
            return payload, validate_measurements(request, machine, payload)

        def reserved():
            claims = PrinterJob.objects.filter(device=device, makerspace=makerspace, terminal_operation_id=operation_id)
            if not claims.exists():
                return False
            prior = current_job_in_binding(device, binding, claims.exclude(pk=job.pk))
            if prior is not None and printer_claim_in_binding(prior, binding):
                raise PrinterConflict(gettext("Operation identity has already been used."))
            return True

        def resolve(*, recovering=False, refusal=NotFound):
            if recovering:
                validate_storable()
            return resolve_report_replay(
                current=current, replay=replay, validate=validate, recovering=recovering, refusal=refusal,
                reserved=reserved)

        repeated, result = resolve()
        if repeated:
            return result, False
        payload, consumables = result
        try:
            with transaction.atomic():
                _write_claim(job, command, device, binding, payload, consumables, hold=hold, pending_ack=pending_ack)
        except IntegrityError as exc:
            constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
            if constraint == "printer_operation_once":
                return resolve(recovering=True)[1], False
            if constraint == "printer_consumable_once":
                return resolve(recovering=True, refusal=_claim_conflict)[1], False
            raise _claim_conflict() from exc
        return job, True


def _claim_conflict():
    return PrinterConflict(gettext("Operation identity conflicts with an existing report."))


def _write_claim(job, command, device, binding, payload, consumables, *, hold, pending_ack):
    makerspace = job.makerspace
    job.terminal_operation_id = payload["operation_id"]
    job.report_sha256 = fingerprint(payload)
    job.reported_at = timezone.now()
    for field in ("outcome", "actual_minutes", "failure_reason", "percent_complete", "actual_grams", "actual_quantity"):
        setattr(job, field, payload[field])
    hold = hold or (job.outcome == "completed" and awaits_staff_price(job.service_request))
    job.state = "reported" if auto_applies(binding) and not hold else "needs_review"
    job.save(update_fields=["terminal_operation_id", "report_sha256", "reported_at", "outcome", "actual_minutes",
                           "failure_reason", "percent_complete", "actual_grams", "actual_quantity", "state"])
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('app.printer_claim_job', %s, true)", [str(job.pk)])
    for item in payload["consumptions"]:
        PrinterJobConsumption.objects.create(job=job, machine_consumable=consumables[item["machine_consumable_id"]],
            machine_consumable_id_snapshot=item["machine_consumable_id"], quantity=item["quantity"])
    record(makerspace, device, "printer_result_claimed", job=job, command=command, outcome=job.outcome,
           binding_scope=binding_scope(binding))
    if job.state == "needs_review":
        record(makerspace, device, "printer_result_needs_review", job=job, command=command, outcome="manual_approval")
    if pending_ack:
        # A signed request interrupted after commit can finish its first acknowledgement.
        record_audit(None, pending_ack, makerspace=makerspace, target=job)


def telemetry(principal, job_id, data):
    serializer = TelemetrySerializer(data=data)
    serializer.validate_storable(data)
    serializer.is_valid(raise_exception=True)
    payload = serializer.validated_data
    with transaction.atomic():
        makerspace, device = locked_device(principal)
        job, command = owned_job(device, job_id, conceal_previous_key=True)
        request, _machine, _binding = live_target(job, device, require_running=False, conceal=True)
        if command.status != "acknowledged" or job.state != "awaiting":
            raise PrinterConflict(gettext("Telemetry requires an acknowledged nonterminal job."))
        require_running_request(request)
        if payload["external_job_id"] != job.external_job_id:
            raise PrinterConflict(gettext("External job identity does not match."))
        now = timezone.now()
        job.telemetry_state = payload["telemetry_state"]
        job.progress_percent = payload["progress_percent"]
        job.telemetry_at = now
        job.save(update_fields=["telemetry_state", "progress_percent", "telemetry_at"])
        device.last_seen_at = now
        device.save(update_fields=["last_seen_at"])
        record(makerspace, device, "printer_telemetry_received", job=job, command=command)
        return job
