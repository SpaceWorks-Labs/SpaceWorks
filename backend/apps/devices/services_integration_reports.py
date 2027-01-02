"""Integrated printer queue and reports for staff-started runs (decision order in ``report_replay``)."""
from contextlib import suppress

from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.audit import services as audit
from apps.core.lock_order import makerspace_write_boundary
from apps.devices.errors_integrations import IntegrationConflict
from apps.devices.errors_printers import PrinterConflict, PrinterReportReplayConflict
from apps.devices.integration_access import device_binding, require_integrations
from apps.devices.models import DeviceCommand, PrinterJob
from apps.devices.printer_access import current_job_in_binding, jobs_in_command_scope, locked_device, owned_job
from apps.devices.report_replay import (
    DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING, binding_generation, binding_scope, close_locked_session,
    integration_ack_fields, legacy_result, normalize_run_id, printer_claim_in_binding, require_job_generation,
    resolve_report_replay, scoped_receipt, target_audits, terminal_key_matches, validation_before_lookup)
from apps.devices.serializers_printers import JobSerializer
from apps.devices.services_integration_queue import LIVE_STATES, job_queue as job_queue  # noqa: F401
from apps.devices.services_printer_apply import apply_report
from apps.devices.services_printer_events import record
from apps.devices.services_printer_reports import claim_result, report_operation_id
from apps.machines.models import MachineServiceRequest
from apps.tenant_migration.gate_errors import SourceMigrationGateError

Status = MachineServiceRequest.Status


class UnresolvedRun(IntegrationConflict):
    """The current request or command is not ready for a report."""


def report_job(principal, request_id, serializer):
    serializer.validate_storable(serializer.initial_data)
    data = serializer.initial_data if isinstance(serializer.initial_data, dict) else {}
    starting = (event := data.get("event")) == "started"
    admitted_signer = False
    try:
        with transaction.atomic(), validation_before_lookup(
            lambda: serializer.is_valid(raise_exception=True), admission_errors=(PermissionDenied,),
        ) as require_valid:
            _space, device = locked_device(principal, gate=require_integrations)
            admitted_signer = True
            binding, machine, _integration = device_binding(device)
            jobs = jobs_in_command_scope(device, machine).filter(
                service_request_id=request_id, created_at__gte=binding.created_at).exclude(state=PrinterJob.State.CANCELLED)
            external = normalize_run_id(data.get("external_job_id"))
            try:
                target, request, binding = _admit_report(device, request_id, jobs, external, starting=starting)
            except NotFound as exc:
                require_valid()
                if starting:
                    raise UnresolvedRun(gettext("This job is not in the device's queue."), code="job_unknown") from exc
                raise UnresolvedRun(gettext("Report the start of this job first."), code="job_not_reported_started") from exc
            except IntegrationConflict:
                require_valid()
                raise
            if starting:
                if target and terminal_key_matches(target, binding, report_operation_id(data)):
                    raise PrinterReportReplayConflict(gettext("Terminal report is immutable."))
                job = target or _attach_admitted(device, binding, request, external, serializer)
                return _finish_effects(principal, event, job, request.status, binding, start_serializer=serializer)
            job = _claim_terminal(principal, target, event, serializer)
        return _finish_terminal(principal, request_id, event, job)
    except (NotFound, PermissionDenied, UnresolvedRun, ValidationError) as exc:
        if admitted_signer and serializer.is_valid():
            _audit_refused(principal, request_id, event, exc.default_code)
        raise
    except Exception as exc:
        if not isinstance(exc, PrinterConflict) and (code := getattr(exc, "default_code", "refused")) != "job_conflict":
            _audit_refused(principal, request_id, event, code)
        raise


def _finish_effects(principal, event, job, request_status, binding, *, start_serializer=None):
    audits = target_audits(job)
    receipts = audits.filter(action="machine_service.agent_report_applied")
    scope = binding_scope(binding)
    current_receipts = receipts.filter(Q(meta__binding_scope=scope) | ~Q(meta__has_key="binding_scope"))
    acknowledgements = {meta["event"]: {**meta, "recorded_at": created_at}
                        for meta, created_at in current_receipts.order_by("-pk").values_list("meta", "created_at")}
    starting = event == "started"
    in_progress = request_status == Status.IN_PROGRESS
    same_run = (start_serializer is None or
                normalize_run_id(start_serializer.initial_data.get("external_job_id")) == job.external_job_id)

    def replay(receipt):
        if start_serializer is not None and start_serializer.initial_data.keys() - {"event", "external_job_id"}:
            raise PrinterConflict(gettext("A started report carries only event and external_job_id."))
        job.integration_acknowledgement = receipt.get("acknowledgement")
        if job.integration_acknowledgement is None:
            job.integration_acknowledgement = integration_ack_fields(
                job, event, state=receipt["job_state"], recorded_at=receipt["recorded_at"])
        return job

    repeated, result = resolve_report_replay(
        current=lambda _rechecking: acknowledgements.get(event) if same_run else None, replay=replay,
        reserved=lambda: same_run and receipts.filter(meta__event=event).exists(),
        validate=lambda: _validate_start(start_serializer, request_status, late=bool(acknowledgements))
        if starting else None)
    if repeated:
        return result
    terminal_recorded = bool(acknowledgements.keys() & {"completed", "failed"})

    from apps.machines.sessions_device import _open
    from apps.machines.sessions_state import sessions_on
    sessions_enabled = sessions_on(job.makerspace)
    request_id = job.service_request_id
    if not starting:
        if not audits.filter(action__in=(DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING)).exists():
            state, applied_at = legacy_result(job, audits)
            acknowledgement = integration_ack_fields(job, event, state=state)
            if applied_at is not None:
                acknowledgement["applied_at"] = JobSerializer().fields["applied_at"].to_representation(applied_at)
            if sessions_enabled and "started" in acknowledgements:
                close_locked_session(job)
            _audit_applied(principal, request_id, event, job, acknowledgement, scope)
            job.integration_acknowledgement = acknowledgement
            return job
        if in_progress and job.state == PrinterJob.State.REPORTED:
            with suppress(PrinterConflict, ValidationError):
                job = apply_report(principal, job.pk)

    if (in_progress or starting) and "started" not in acknowledgements:
        if sessions_enabled:
            _open(job)
        acknowledgements["started"] = _audit_applied(
            principal, request_id, "started", job, integration_ack_fields(job, "started"), scope)
        if terminal_recorded and sessions_enabled:
            close_locked_session(job)
    if not starting:
        if sessions_enabled:
            close_locked_session(job)
        state = legacy_result(job, audits)[0] if job.processed_by_id is not None else None
        acknowledgements[event] = _audit_applied(
            principal, request_id, event, job, integration_ack_fields(job, event, state=state), scope)
    job.integration_acknowledgement = acknowledgements[event]["acknowledgement"]
    return job


def _attach(principal, request_id, external_job_id, *, serializer=None):
    """Attach a run without opening a session or recording a report acknowledgement."""
    with transaction.atomic():
        _space, device = locked_device(principal, gate=require_integrations)
        request, binding = _require_report_target(device, request_id, starting=True)
        return _attach_admitted(device, binding, request, external_job_id, serializer)


def _validate_start(serializer, status, *, late=False):
    if serializer is not None:
        type(serializer)(data=serializer.initial_data, context=serializer.context).is_valid(raise_exception=True)
    if status != Status.IN_PROGRESS and not late:
        error = IntegrationConflict if status == Status.ACCEPTED else UnresolvedRun
        raise error(gettext("Staff must start this job on the device's machine first."), code="job_not_started")


def _attach_admitted(device, binding, request, external_job_id, serializer):
    request_id, machine = request.pk, binding.machine
    jobs = PrinterJob.objects.filter(makerspace_id=device.makerspace_id)
    runs = jobs.filter(device=device, external_job_id=external_job_id)
    current_runs = jobs_in_command_scope(device, machine).filter(
        service_request_id=request_id, external_job_id=external_job_id, created_at__gte=binding.created_at,
        command__status=DeviceCommand.Status.ACKNOWLEDGED,
    ).exclude(state=PrinterJob.State.CANCELLED)

    def current(rechecking):
        job = scoped_receipt(current_runs, rechecking)
        if job is not None:
            require_job_generation(job, device, binding)
        return job

    def reserved():
        if runs.exists():
            if current_job_in_binding(device, binding, runs):
                raise IntegrationConflict(gettext("This run identity is already used."), code="job_conflict")
            return True
        return jobs.filter(service_request_id=request_id, state__in=LIVE_STATES).exists()

    def resolve(*, recovering=False):
        if recovering and serializer is not None:
            serializer.validate_storable(serializer.initial_data)
        return resolve_report_replay(
            current=current, replay=lambda job: job,
            validate=lambda: _validate_start(serializer, request.status), reserved=reserved, recovering=recovering)

    repeated, job = resolve()
    if repeated:
        return job
    makerspace = device.makerspace
    try:
        with transaction.atomic():
            now = timezone.now()
            command = DeviceCommand.objects.create(
                makerspace=makerspace, device=device, device_key_version=device.key_version,
                status=DeviceCommand.Status.ACKNOWLEDGED, acknowledged_at=now)
            job = PrinterJob.objects.create(
                command=command, makerspace=makerspace, device=device, machine=machine, service_request_id=request_id,
                machine_id_snapshot=machine.pk, machine_name=machine.name, service_request_id_snapshot=request.pk,
                service_request_name=f"Request {request.pk}", external_job_id=external_job_id)
            record(makerspace, device, "printer_job_created", job=job, command=command, outcome="agent_started",
                   binding_scope=binding_generation(binding, device.key_version))
            return job
    except IntegrityError as exc:
        constraint = getattr(getattr(exc.__cause__, "diag", None), "constraint_name", None)
        if constraint in ("printer_external_job_once", "printer_live_request_once"):
            return resolve(recovering=True)[1]
        raise IntegrationConflict(gettext("This run identity is already used."), code="job_conflict") from exc


def _admit_report(device, request_id, jobs, external, *, starting):
    candidate = jobs.filter(external_job_id=external).first() if external is not None else None
    if candidate is None and (external is None or starting):
        candidate = jobs.order_by("-created_at", "pk").first()
    if candidate is None and not starting:
        raise NotFound()
    request, binding = _require_report_target(device, request_id, job=candidate, starting=starting)
    job, command = owned_job(device, candidate.pk, conceal_previous_key=True) if candidate else (None, None)
    if job is not None and job.state == PrinterJob.State.CANCELLED:
        raise NotFound()
    if job is None and PrinterJob.objects.filter(makerspace_id=device.makerspace_id, service_request=request,
                                                 state__in=LIVE_STATES).exists():
        raise NotFound()
    if command and command.status != DeviceCommand.Status.ACKNOWLEDGED:
        raise UnresolvedRun(gettext("Staff must start this job on the device's machine first."), code="job_not_started")
    if job is not None and external is not None and external != job.external_job_id:
        raise IntegrationConflict(gettext("This job already has a different printer run."), code="job_conflict")
    return job, request, binding


def _claim_terminal(principal, target, event, serializer):
    def prepare(replaying):
        if not replaying:
            type(serializer)(data=serializer.initial_data, context=serializer.context).is_valid(raise_exception=True)
        elif event not in ("completed", "failed") or serializer.initial_data.keys() - serializer.fields.keys():
            raise PrinterReportReplayConflict(gettext("Terminal report is immutable."))
        return serializer.result_payload()

    return claim_result(principal, target.pk, serializer.initial_data, hold=event == "failed",
                        pending_ack=INTEGRATION_ACK_PENDING, prepare=prepare,
                        validate_storable=lambda: serializer.validate_storable(serializer.initial_data))[0]


def _finish_terminal(principal, request_id, event, job):
    with transaction.atomic():
        _space, device = locked_device(principal, gate=require_integrations)
        request, binding = _require_report_target(device, request_id, job=job)
        job, command = owned_job(device, job.pk, conceal_previous_key=True)
        if not printer_claim_in_binding(job, binding):
            raise NotFound()
        if command.status != DeviceCommand.Status.ACKNOWLEDGED or job.state == PrinterJob.State.CANCELLED:
            raise PrinterConflict(gettext("Result requires an acknowledged command."))
        return _finish_effects(principal, event, job, request.status, binding)


def _require_report_target(device, request_id, *, job=None, starting=False):
    binding, machine, _integration = device_binding(device)
    scope = Q(assigned_machine=machine)
    if starting and job is None:
        scope |= Q(status=Status.ACCEPTED) & (Q(queue__machine_type_id=machine.machine_type_id) | Q(bucket__machine=machine))
    if job is not None:
        if (job.machine_id, job.service_request_id) != (machine.pk, request_id):
            raise NotFound()
        require_job_generation(job, device, binding)
    request = MachineServiceRequest.objects.select_for_update(of=("self",)).filter(
        scope, pk=request_id, makerspace_id=device.makerspace_id).first()
    if request is None:
        raise NotFound()
    locked_binding, locked_machine, _integration = device_binding(device, lock=True)
    expected = binding.pk, machine.pk, machine.machine_type_id
    if (locked_binding.pk, locked_machine.pk, locked_machine.machine_type_id) != expected:
        raise NotFound()
    return request, locked_binding


def _audit_applied(principal, request_id, event, job, acknowledgement, scope):
    meta = {"device_id": str(principal.device_id), "service_request_id": int(request_id), "event": event,
            "printer_job_id": str(job.pk), "job_state": acknowledgement["state"],
            "acknowledgement": acknowledgement, "binding_scope": scope}
    audit.record(None, "machine_service.agent_report_applied", makerspace=job.makerspace, target=job, meta=meta)
    return meta


def _audit_refused(principal, request_id, event, code):
    from apps.makerspaces.models import Makerspace
    if (space := Makerspace.objects.filter(pk=principal.makerspace_id).first()) is None:
        return
    meta = {"device_id": str(principal.device_id), "service_request_id": int(request_id),
            "event": event, "code": str(code)[:48]}
    try:
        with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
            audit.record(None, "machine_service.agent_report_refused", makerspace=space, meta=meta)
    except (NotFound, SourceMigrationGateError):
        _record_gated_refusal(space, meta)


def _record_gated_refusal(space, meta):
    audit.record(None, "machine_service.agent_report_refused", makerspace=space, meta=meta)
