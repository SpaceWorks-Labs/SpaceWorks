"""Round 7: signed device result/report retries (label, printer, integrated agent).

Each writer's own replay promise, read from its implementing code:
- label result (services_label_results.py:29-40): a stored ``LabelPrintResult``
  keyed by (makerspace, operation_id) is returned for the identical payload; a
  changed outcome under the same key is ``409 label_conflict``.
- printer result (services_printer_reports.py): a reported job keeps its
  ``terminal_operation_id`` + ``report_sha256``; the identical report is a no-op,
  any other is ``409 printer_conflict``.
- integrated agent report (services_integration_reports.py): ``started`` with the
  same external job id returns its original acknowledgement. A different start run is ``409 job_conflict``.
  Terminal reports use the printer claim above and require a current explicit run or the malformed-ID retry fallback.
  A start reusing that run's terminal key is ``409 printer_conflict``.
Every retry is a fresh signed request (one new transport nonce, asserted by the
signed effect snapshot); no domain, money, audit or outbound row may change.
"""
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.devices.models import LabelPrintResult, PrinterJob
from apps.devices.serializers_labels import LabelReceiptSerializer
from apps.devices.serializers_printers import JobSerializer
from tests.census.defects_census_D02 import replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

# Committed setup (like the other D02 replay proofs): the case builders write through tenant-write
# admission, whose shared source-gate xact lock a wrapping test atomic would hold into the HTTP call.
pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_machine_service,
              pytest.mark.area_audit]
CASES = {
    "apps.devices.views_labels.LabelResultView:POST": "label",
    "apps.devices.views_printer_protocol.DevicePrinterResultView:POST": "printer",
    "apps.devices.views_integrations.DeviceIntegrationJobReportView:POST": "integration",
}


def _replay(send, body, expected):
    first = send(body)
    assert (first.status_code, first.data) == (200, expected()), first.data
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before, signed=True)
    return first, before


def test_label_result_retry_returns_the_stored_receipt():
    from tests.devices.helpers_labels import label_case, signed_call
    case = label_case("d02-label-result", acknowledged=True)
    body = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    audits = AuditLog.objects.count()
    send = lambda data: signed_call(case, "devices:device-label-command-result", body=data)  # noqa: E731
    receipt = lambda: LabelReceiptSerializer(LabelPrintResult.objects.get(operation_id=body["operation_id"])).data  # noqa: E731
    _replay(send, body, receipt)
    assert LabelPrintResult.objects.filter(operation_id=body["operation_id"]).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "devices.label_command_succeeded"]


def test_label_result_changed_outcome_under_the_same_key_is_a_typed_conflict():
    from tests.devices.helpers_labels import label_case, signed_call
    case = label_case("d02-label-conflict", acknowledged=True)
    body = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    send = lambda data: signed_call(case, "devices:device-label-command-result", body=data)  # noqa: E731
    assert send(body).status_code == 200
    before = effects(signed=True)
    refused = send({**body, "outcome": "failed", "result_code": "printer_error"})
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "label_conflict")
        unchanged(before, signed=True)


def _refusals():
    return AuditLog.objects.filter(action="machine_service.agent_report_refused").count()


def only_refusal_audit(before, refusals):
    """A refused agent report with a readable body changes nothing but its one refusal audit row."""
    after = effects(signed=True)
    assert after["audit.AuditLog"][0] == before["audit.AuditLog"][0] + 1
    assert _refusals() == refusals + 1
    before["audit.AuditLog"] = after["audit.AuditLog"]
    unchanged(before, signed=True)


def _printer(*, auto=False):
    from tests.devices.printer_helpers import printer_case, result_payload, signed_post
    case = printer_case("d02-printer-result-" + uuid4().hex[:6], auto=auto, leased=True)
    body = result_payload(case)
    target = f"/api/v1/device/printer-jobs/{case['job'].pk}/result"
    return case, body, lambda data: signed_post(case, target, data)


def test_printer_result_retry_is_a_no_op_on_the_claimed_report():
    case, body, send = _printer()
    job = lambda: JobSerializer(PrinterJob.objects.get(pk=case["job"].pk)).data  # noqa: E731
    _replay(send, body, job)
    row = PrinterJob.objects.get(pk=case["job"].pk)
    assert (str(row.terminal_operation_id), row.state, row.actual_minutes) == (body["operation_id"], "needs_review", 15)
    assert AuditLog.objects.filter(action="devices.printer_result_claimed", makerspace=case["space"]).count() == 1


def test_printer_result_changed_report_under_the_same_key_is_a_typed_conflict():
    case, body, send = _printer()
    assert send(body).status_code == 200
    before = effects(signed=True)
    refused = send({**body, "actual_minutes": 99})
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "printer_conflict")
        unchanged(before, signed=True)


def test_direct_printer_result_retry_returns_the_original_acknowledgement_after_staff_approval():
    from django.urls import reverse

    from apps.devices.services_printer_bindings import delete_binding

    case, body, send = _printer()
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"],
            first.data["applied_at"], first.data["processed_by"]) == (200, None, "needs_review", None, None)
    approved = case["client"].post(reverse("devices:admin-printer-job-apply", args=[case["job"].pk]), {}, format="json")
    assert (approved.status_code, approved.data.get("code"), approved.data["state"],
            approved.data["processed_by"]) == (200, None, "applied", case["actor"].pk)
    assert approved.data["applied_at"] is not None
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)
    delete_binding(case["actor"], case["binding"].pk)
    before = effects(signed=True)
    refused = send(body)
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)


def test_direct_printer_result_replays_reported_after_auto_apply_is_disabled_and_staff_approves(monkeypatch):
    from django.urls import reverse

    from apps.devices import services_printer_apply
    from apps.devices.services_printer_bindings import update_binding

    case, body, send = _printer(auto=True)
    claim = services_printer_apply.claim_result

    def switch_off_after_claim(principal, job_id, data, **kwargs):
        job, claimed = claim(principal, job_id, data, **kwargs)
        assert claimed is True and job.state == PrinterJob.State.REPORTED
        binding = update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": False})
        assert binding.auto_apply_terminal is False
        return job, claimed

    with monkeypatch.context() as scoped:
        scoped.setattr(services_printer_apply, "claim_result", switch_off_after_claim)
        first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"],
            first.data["applied_at"], first.data["processed_by"]) == (200, None, "reported", None, None)
    audits = AuditLog.objects.filter(makerspace=case["space"], target_id=str(case["job"].pk),
                                     action="devices.printer_result_acknowledged")
    assert audits.get().meta == {"state": "reported", "applied_at": None, "processed_by": None}

    approved = case["client"].post(reverse("devices:admin-printer-job-apply", args=[case["job"].pk]), {}, format="json")
    assert (approved.status_code, approved.data.get("code"), approved.data["state"],
            approved.data["processed_by"]) == (200, None, "applied", case["actor"].pk)
    assert approved.data["applied_at"] is not None
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)


def test_legacy_direct_printer_result_replay_omits_later_staff_approval():
    from apps.devices.services_printer_apply import apply_report, approve_report
    from apps.devices.services_printer_bindings import update_binding
    from apps.devices.services_printer_reports import claim_result

    case, body, send = _printer(auto=True)
    job, claimed = claim_result(case["principal"], case["job"].pk, body)
    assert (claimed, job.state) == (True, "reported")
    update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": False})
    # The v0.9.3 endpoint serialized the applied-or-held row without recording a receipt.
    original = JobSerializer(apply_report(case["principal"], job.pk)).data
    assert (original["state"], original["applied_at"], original["processed_by"]) == ("reported", None, None)
    approved = approve_report(case["actor"], job.pk)
    assert (approved.state, approved.processed_by_id) == ("applied", case["actor"].pk)
    assert approved.applied_at is not None
    assert not AuditLog.objects.filter(target_id=str(job.pk), action="devices.printer_result_acknowledged").exists()

    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, original)
    unchanged(before, signed=True)


def test_legacy_direct_printer_needs_review_replay_writes_no_audit():
    from apps.devices.services_printer_apply import report_result

    case, body, send = _printer()
    job = report_result(case["principal"], case["job"].pk, body)
    original = JobSerializer(job).data
    assert (original["state"], original["applied_at"], original["processed_by"]) == ("needs_review", None, None)
    assert not AuditLog.objects.filter(target_id=str(job.pk), action="devices.printer_result_acknowledged").exists()

    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, original)
    unchanged(before, signed=True)


def test_direct_printer_result_unacknowledged_command_conceals_a_historical_key():
    from django.urls import reverse

    from apps.devices.services_printer_jobs import create_job
    from tests.devices.helpers import enroll
    from tests.devices.printer_helpers import signed_post
    from tests.devices.sim_agent import started_request

    case, body, send = _printer(auto=True)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    device = case["device"]
    grant = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[device.pk]))
    assert (grant.status_code, grant.data.get("code"), grant.data["purpose"]) == (201, None, "rotate")
    rotated, case["private"], _public = enroll(grant.data)
    assert (rotated.status_code, rotated.data.get("code")) == (200, None)
    device.refresh_from_db()
    row = started_request(case)
    job = create_job(case["actor"], case["space"].pk, binding_id=case["binding"].pk,
                     service_request_id=row.pk, external_job_id="queued-run")
    assert (job.command.status, job.command.device_key_version) == ("queued", device.key_version)
    target = f"/api/v1/device/printer-jobs/{job.pk}/result"
    payload = {**body, "external_job_id": job.external_job_id}

    before = effects(signed=True)
    unused = signed_post(case, target, {**payload, "operation_id": str(uuid4())})
    assert (unused.status_code, unused.data.get("code")) == (409, "printer_conflict")
    unchanged(before, signed=True)
    before = effects(signed=True)
    historical = signed_post(case, target, payload)
    assert (historical.status_code, historical.data.get("code"), historical.content) == (
        409, "printer_conflict", unused.content)
    unchanged(before, signed=True)


def test_direct_printer_result_retry_preserves_unlinked_consumable_while_awaiting_review():
    from apps.machines.models import MachineConsumable
    from apps.machines.services_consumables import unlink_consumable

    case, body, send = _printer()
    consumable = MachineConsumable.objects.create(
        machine=case["machine"], measurement="grams", label="Printer material", remaining=100,
    )
    body["consumptions"] = [{"machine_consumable_id": consumable.pk, "quantity": "7.50"}]
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "needs_review")
    assert first.data["consumptions"] == [{
        "machine_consumable": consumable.pk, "machine_consumable_id_snapshot": consumable.pk, "quantity": "7.50",
    }]
    unlink_consumable(case["machine"], case["actor"], consumable)
    claim = case["job"].consumptions.get()
    assert (claim.machine_consumable_id, claim.machine_consumable_id_snapshot) == (None, consumable.pk)
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)


def _integrated(*, auto=False):
    from tests.devices.sim_agent import integrated_case, started_request
    case = integrated_case("d02-agent-" + uuid4().hex[:6], auto=auto)
    row = started_request(case)
    return case, row, lambda data: case["agent"].report(row.pk, **data)


def _applied(case):
    return list(AuditLog.objects.filter(action="machine_service.agent_report_applied",
                                        makerspace=case["space"]).order_by("pk").values_list("meta__event", flat=True))


@pytest.mark.parametrize("event", ["started", "completed"])
def test_agent_report_retry_returns_the_same_job_and_audits_once(event):
    case, row, send = _integrated()
    started = {"event": "started", "external_job_id": "vendor-d02"}
    body = started
    if event == "completed":
        assert send(started).status_code == 200
        body = {"event": "completed", "external_job_id": "vendor-d02", "operation_id": str(uuid4()),
                "actual_minutes": 12, "consumptions": []}
    job = lambda: JobSerializer(PrinterJob.objects.get(service_request=row, external_job_id="vendor-d02")).data  # noqa: E731
    first = send(body)
    assert (first.status_code, first.data) == (200, job()), first.data
    assert _applied(case) == (["started"] if event == "started" else ["started", "completed"])
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before, signed=True)


@pytest.mark.parametrize("event", ["started", "completed"])
def test_agent_report_changed_run_under_the_same_identity_is_a_typed_conflict(event):
    case, row, send = _integrated()
    started = {"event": "started", "external_job_id": "vendor-d02"}
    assert send(started).status_code == 200
    if event == "started":
        body, changed, code = started, {**started, "external_job_id": "vendor-other"}, "job_conflict"
    else:
        body = {"event": "completed", "external_job_id": "vendor-d02", "operation_id": str(uuid4()),
                "actual_minutes": 12, "consumptions": []}
        changed, code = {**body, "actual_minutes": 99}, "printer_conflict"
        assert send(body).status_code == 200
    before = effects(signed=True)
    refused = send(changed)
    assert (refused.status_code, refused.data.get("code")) == (409, code)
    unchanged(before, signed=True)


def _start_terminal(send):
    started = send({"event": "started", "external_job_id": "run-1"})
    assert (started.status_code, started.data.get("code"), started.data["state"]) == (200, None, "awaiting")
    return {"event": "completed", "external_job_id": "run-1", "operation_id": str(uuid4()),
            "actual_minutes": 12, "consumptions": []}


@pytest.mark.parametrize("changed,field,code", [
    pytest.param({"event": "paused"}, "event", "invalid_choice", id="event"),
    pytest.param({"external_job_id": ""}, "external_job_id", "blank", id="blank-run-id"),
    pytest.param({"external_job_id": "run\x00"}, "external_job_id", "null_characters_not_allowed", id="nul-run-id"),
    pytest.param({"external_job_id": "run\ud800"}, "external_job_id", "surrogate_characters_not_allowed", id="surrogate-run-id"),
    pytest.param({"external_job_id": "r" * 121}, "external_job_id", "max_length", id="overlong-run-id"),
    pytest.param({"external_job_id": [123]}, "external_job_id", "invalid", id="non-scalar-run-id"),
])
def test_agent_terminal_key_is_resolved_before_validating_run_fields(changed, field, code):
    _case, _row, send = _integrated(auto=True)
    body = _start_terminal(send)
    malformed = {**body, **changed}
    before = effects(signed=True)
    fresh = send(malformed)
    assert (fresh.status_code, set(fresh.data), fresh.data[field][0].code) == (400, {field}, code)
    unchanged(before, signed=True)

    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    before = effects(signed=True)
    retry = send(malformed)
    if code in {"null_characters_not_allowed", "surrogate_characters_not_allowed", "max_length"}:
        assert (retry.status_code, retry.content, retry.data[field][0].code) == (400, fresh.content, code)
    else:
        assert (retry.status_code, retry.data.get("code")) == (409, "printer_conflict")
    unchanged(before, signed=True)
    if field == "external_job_id":
        before = effects(signed=True)
        unused = send({**malformed, "operation_id": str(uuid4())})
        assert (unused.status_code, unused.content, unused.data[field][0].code) == (400, fresh.content, code)
        unchanged(before, signed=True)


def test_agent_terminal_replay_conceals_the_previous_machine_after_rebinding():
    from apps.devices.services_printer_bindings import create_binding, delete_binding
    from apps.machines.models import Machine

    case, row, send = _integrated(auto=True)
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    replacement = Machine.objects.create(makerspace=case["space"], machine_type=case["machine"].machine_type,
                                         name="Replacement printer")
    delete_binding(case["actor"], case["binding"].pk)
    create_binding(case["actor"], case["space"].pk, device_id=case["device"].pk, machine_id=replacement.pk)
    # No run of this device is in the new binding, so the report reads as one whose start was never reported.
    before, refusals = effects(signed=True), _refusals()
    refused = send(body)
    assert (refused.status_code, refused.data.get("code")) == (409, "job_not_reported_started")
    assert "id" not in refused.data
    only_refusal_audit(before, refusals)
    before, refusals = effects(signed=True), _refusals()
    missing = case["agent"].report(row.pk + 90_000, **body)
    assert (missing.status_code, missing.data.get("code")) == (409, "job_not_reported_started")
    assert missing.content == refused.content
    only_refusal_audit(before, refusals)


def test_agent_start_retry_after_completion_returns_the_original_acknowledgement():
    case, row, send = _integrated(auto=True)
    started = {"event": "started", "external_job_id": "run-1"}
    first = send(started)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "awaiting")
    terminal = send({"event": "completed", "external_job_id": "run-1", "operation_id": str(uuid4()),
                     "actual_minutes": 12, "consumptions": []})
    assert (terminal.status_code, terminal.data.get("code"), terminal.data["state"]) == (200, None, "applied")
    row.refresh_from_db()
    assert row.status == "completed" and terminal.data["applied_at"] is not None
    before = effects(signed=True)
    retry = send(started)
    assert (retry.status_code, retry.data) == (200, first.data)
    assert _applied(case) == ["started", "completed"]
    unchanged(before, signed=True)


def test_first_agent_start_after_direct_printer_completion_is_inert():
    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_printer_jobs import create_job
    from apps.machines.models import MachineSession

    case, row, send = _integrated(auto=True)
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    job = create_job(case["actor"], space.pk, binding_id=case["binding"].pk,
                     service_request_id=row.pk, external_job_id="direct-run")
    principal = DevicePrincipal.from_device(case["device"])
    lease = lease_command(principal)
    acknowledge(principal, job.command_id, lease["lease_token"])
    body = {
        "external_job_id": job.external_job_id, "operation_id": str(uuid4()),
        "actual_minutes": 12, "consumptions": [],
    }
    terminal = case["agent"].post(f"/api/v1/device/printer-jobs/{job.pk}/result", {**body, "outcome": "completed"})
    assert (terminal.status_code, terminal.data.get("code"), terminal.data["state"]) == (200, None, "applied")
    row.refresh_from_db()
    assert row.status == "completed"
    assert not MachineSession.objects.filter(service_request=row).exists()
    assert _applied(case) == []

    before, refusals = effects(signed=True), _refusals()
    refused = send({"event": "started", "external_job_id": job.external_job_id})
    assert (refused.status_code, refused.data.get("code")) == (409, "job_not_started")
    only_refusal_audit(before, refusals)

    completion = send({**body, "event": "completed"})
    assert (completion.status_code, completion.data.get("code"), completion.data["state"]) == (200, None, "applied")
    assert _applied(case) == ["completed"]
    before = effects(signed=True)
    changed = send({**body, "event": "started"})
    assert (changed.status_code, changed.data.get("code")) == (409, "printer_conflict")
    unchanged(before, signed=True)


def test_agent_terminal_key_conceals_an_unknown_external_run_without_audit():
    _, _, send = _integrated()
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "needs_review")
    before, refusals = effects(signed=True), _refusals()
    refused = send({**body, "external_job_id": "run-2"})
    assert (refused.status_code, refused.data.get("code")) == (409, "job_not_reported_started")
    only_refusal_audit(before, refusals)


@pytest.mark.parametrize("event,status,code", [("started", 400, None), ("completed", 409, "job_not_reported_started")])
def test_agent_wrong_run_refuses_before_looking_up_the_key(event, status, code):
    from tests.devices.sim_agent import started_request

    case, _, send = _integrated(auto=True)
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    second = started_request(case)
    agent = case["agent"]
    attached = agent.report(second.pk, event="started", external_job_id="run-2")
    assert (attached.status_code, attached.data.get("code"), attached.data["state"]) == (200, None, "awaiting")
    report = {**body, "event": event} if event == "completed" else {"event": event, "operation_id": body["operation_id"]}
    # A started report with an operation_id is refused for its body (400, unaudited); a terminal one for its run.
    check = only_refusal_audit if event == "completed" else lambda before, _refusals: unchanged(before, signed=True)
    for run_id in ("unknown-run", "run-1", 123):
        wrong_run = {**report, "external_job_id": run_id}
        before, refusals = effects(signed=True), _refusals()
        unused = agent.report(second.pk, **{**wrong_run, "operation_id": str(uuid4())})
        assert (unused.status_code, unused.data.get("code")) == (status, code)
        check(before, refusals)
        before, refusals = effects(signed=True), _refusals()
        refused = agent.report(second.pk, **wrong_run)
        assert (refused.status_code, refused.data.get("code"), refused.content) == (status, code, unused.content)
        check(before, refusals)
        if event == "started":
            before = effects(signed=True)
            conflict = agent.report(second.pk, event="started", external_job_id=run_id)
            assert (conflict.status_code, conflict.data.get("code")) == (409, "job_conflict")
            unchanged(before, signed=True)



def test_agent_terminal_retry_is_write_free_after_auto_apply_returns(monkeypatch):
    from apps.devices import services_integration_reports
    from apps.devices.services_printer_bindings import update_binding
    from apps.machines.models import MachineSession

    case, row, send = _integrated(auto=True)
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    body = _start_terminal(send)
    apply = services_integration_reports.apply_report

    def switch_off_before_application(principal, job_id):
        assert PrinterJob.objects.get(pk=job_id).state == "reported"
        update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": False})
        return apply(principal, job_id)

    with monkeypatch.context() as scoped:
        scoped.setattr(services_integration_reports, "apply_report", switch_off_before_application)
        first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "reported")
    row.refresh_from_db()
    assert row.status == "in_progress"
    session = MachineSession.objects.get(service_request=row, source="device")
    assert session.ended_at is not None
    original_stop = session.ended_at
    assert _applied(case) == ["started", "completed"]

    update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": True})
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)
    row.refresh_from_db()
    session.refresh_from_db()
    assert (row.status, session.ended_at) == ("in_progress", original_stop)
    assert PrinterJob.objects.get(pk=first.data["id"]).state == "reported"
    assert not AuditLog.objects.filter(action="machine_service.completed", target_id=str(row.pk)).exists()
    assert AuditLog.objects.filter(action="machine_session.stopped", makerspace=space).count() == 1
    assert _applied(case) == ["started", "completed"]
    before = effects(signed=True)
    again = send(body)
    assert (again.status_code, again.data) == (200, first.data)
    unchanged(before, signed=True)


def test_agent_terminal_request_replays_saved_reported_acknowledgement(monkeypatch):
    from apps.devices import services_integration_reports
    from apps.devices.services_printer_bindings import update_binding
    from apps.machines.service_workflow_actions import complete

    case, row, send = _integrated(auto=True)
    body = _start_terminal(send)
    apply = services_integration_reports.apply_report

    def switch_off_before_application(principal, job_id):
        update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": False})
        return apply(principal, job_id)

    with monkeypatch.context() as scoped:
        scoped.setattr(services_integration_reports, "apply_report", switch_off_before_application)
        first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "reported")
    finished = complete(row, case["actor"], actual_minutes=13, consumptions=[])
    assert (finished.status, finished.actual_minutes) == ("completed", 13)
    assert PrinterJob.objects.get(pk=first.data["id"]).state == "reported"

    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)


def test_agent_terminal_retry_returns_original_acknowledgement_after_staff_approval():
    from apps.devices.services_printer_apply import approve_report

    case, _, send = _integrated()
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"],
            first.data["applied_at"], first.data["processed_by"]) == (200, None, "needs_review", None, None)
    approved = approve_report(case["actor"], first.data["id"])
    assert (approved.state, approved.processed_by_id) == ("applied", case["actor"].pk)
    assert approved.applied_at is not None
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data) == (200, first.data)
    unchanged(before, signed=True)


@pytest.mark.parametrize("scope_change", ["credential", "machine"])
def test_terminal_key_reuse_after_a_command_scope_change_is_concealed(scope_change):
    from django.urls import reverse

    from apps.devices.services_printer_bindings import create_binding, delete_binding
    from apps.machines.models import Machine
    from tests.devices.helpers import enroll
    from tests.devices.sim_agent import started_request

    case, first_request, send = _integrated(auto=True)
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    original = PrinterJob.objects.get(pk=first.data["id"])
    agent, device = case["agent"], case["device"]
    if scope_change == "credential":
        grant = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[device.pk]))
        assert (grant.status_code, grant.data.get("code"), grant.data["purpose"]) == (201, None, "rotate")
        rotated, agent.private, _public = enroll(grant.data)
        assert (rotated.status_code, rotated.data.get("code")) == (200, None)
        device.refresh_from_db()
        assert device.key_version == original.command.device_key_version + 1
    else:
        replacement = Machine.objects.create(makerspace=case["space"], machine_type=case["machine"].machine_type,
                                             name="Replacement printer")
        delete_binding(case["actor"], case["binding"].pk)
        create_binding(case["actor"], case["space"].pk, device_id=device.pk, machine_id=replacement.pk,
                       auto_apply_terminal=True)
        case["machine"] = replacement

    direct_body = {key: value for key, value in body.items() if key != "event"}
    direct_body["outcome"] = body["event"]
    before = effects(signed=True)
    missing_job = agent.post(f"/api/v1/device/printer-jobs/{uuid4()}/result", direct_body)
    assert (missing_job.status_code, missing_job.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)
    for payload in (direct_body, {**direct_body, "actual_minutes": 99}):
        before = effects(signed=True)
        refused = agent.post(f"/api/v1/device/printer-jobs/{original.pk}/result", payload)
        assert (refused.status_code, refused.data.get("code"), refused.content) == (404, "not_found", missing_job.content)
        unchanged(before, signed=True)

    second_request = started_request(case)
    assert second_request.pk != first_request.pk
    before, refusals = effects(signed=True), _refusals()
    missing_start = agent.report(second_request.pk + 90_000, event="started", external_job_id="run-1")
    assert (missing_start.status_code, missing_start.data.get("code")) == (409, "job_unknown")
    only_refusal_audit(before, refusals)
    before, refusals = effects(signed=True), _refusals()
    refused = agent.report(second_request.pk, event="started", external_job_id="run-1")
    # A request the device may serve answers the used run identity as missing; an unserved one has no job.
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    only_refusal_audit(before, refusals)
    started = agent.report(second_request.pk, event="started", external_job_id="run-2")
    assert (started.status_code, started.data.get("code"), started.data["state"]) == (200, None, "awaiting")
    direct_target = f"/api/v1/device/printer-jobs/{started.data['id']}/result"
    body = {**body, "external_job_id": "run-2"}
    before, refusals = effects(signed=True), _refusals()
    missing_request = agent.report(second_request.pk + 90_000, **body)
    assert (missing_request.status_code, missing_request.data.get("code")) == (409, "job_not_reported_started")
    only_refusal_audit(before, refusals)
    before, refusals = effects(signed=True), _refusals()
    refused = agent.report(second_request.pk, **body)
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    only_refusal_audit(before, refusals)
    before = effects(signed=True)
    refused = agent.post(direct_target, {**direct_body, "external_job_id": "run-2"})
    assert (refused.status_code, refused.data.get("code"), refused.content) == (404, "not_found", missing_job.content)
    unchanged(before, signed=True)
    if scope_change == "credential":
        refusals = []
        for key in (body["operation_id"], str(uuid4())):
            before = effects(signed=True)
            mismatch = agent.post(direct_target, {**direct_body, "operation_id": key, "external_job_id": 123})
            assert (mismatch.status_code, mismatch.data.get("code"), mismatch.data["detail"]) == (
                409, "printer_conflict", "External job identity does not match.")
            unchanged(before, signed=True)
            refusals.append(mismatch.content)
        assert refusals[0] == refusals[1]

        for external_job_id in ("", " "):
            blanks = []
            for key in (body["operation_id"], str(uuid4())):
                before = effects(signed=True)
                blank = agent.post(direct_target, {**direct_body, "operation_id": key, "external_job_id": external_job_id})
                assert (blank.status_code, blank.json(), blank.data["external_job_id"][0].code) == (
                    400, {"external_job_id": ["This field may not be blank."]}, "blank")
                unchanged(before, signed=True)
                blanks.append(blank.content)
            assert blanks[0] == blanks[1]
    assert list(PrinterJob.objects.filter(device=device, terminal_operation_id=body["operation_id"])
                .values_list("service_request_id", flat=True)) == [first_request.pk]
    assert PrinterJob.objects.get(pk=started.data["id"]).reported_at is None
    assert _applied(case) == ["started", "completed", "started"]
    assert _refusals() == 4  # the four refused integration reports above

    new_key = str(uuid4())
    claimed = agent.report(second_request.pk, **{**body, "operation_id": new_key})
    assert (claimed.status_code, claimed.data.get("code"), claimed.data["state"]) == (200, None, "applied")
    current_report = {**direct_body, "external_job_id": "run-2"}
    for submit in (
        lambda key: agent.post(direct_target, {**current_report, "operation_id": key}),
        lambda key: agent.report(second_request.pk, **{**body, "operation_id": key}),
    ):
        before = effects(signed=True)
        unused = submit(str(uuid4()))
        assert (unused.status_code, unused.data.get("code")) == (409, "printer_conflict")
        unchanged(before, signed=True)
        before = effects(signed=True)
        historical = submit(body["operation_id"])
        assert (historical.status_code, historical.data.get("code"), historical.content) == (
            409, "printer_conflict", unused.content)
        unchanged(before, signed=True)
    assert list(PrinterJob.objects.filter(device=device, terminal_operation_id=new_key)
                .values_list("service_request_id", flat=True)) == [second_request.pk]


def test_agent_report_after_rotation_conceals_a_historical_run_like_an_unknown_run():
    from django.urls import reverse

    from tests.devices.helpers import enroll

    case, row, send = _integrated(auto=True)
    body = _start_terminal(send)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    grant = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[case["device"].pk]))
    assert (grant.status_code, grant.data.get("code"), grant.data["purpose"]) == (201, None, "rotate")
    rotated, case["agent"].private, _public = enroll(grant.data)
    assert (rotated.status_code, rotated.data.get("code")) == (200, None)

    for known, unknown, code in (
        ({"event": "started", "external_job_id": "run-1"},
         {"event": "started", "external_job_id": "unknown-run"}, "job_not_started"),
        (body, {**body, "external_job_id": "unknown-run", "operation_id": str(uuid4())}, "job_not_reported_started"),
    ):
        before, refusals = effects(signed=True), _refusals()
        missing = case["agent"].report(row.pk, **unknown)
        assert (missing.status_code, missing.data.get("code")) == (409, code)
        only_refusal_audit(before, refusals)
        before, refusals = effects(signed=True), _refusals()
        refused = case["agent"].report(row.pk, **known)
        assert (refused.status_code, refused.data.get("code"), refused.content) == (409, code, missing.content)
        only_refusal_audit(before, refusals)
    assert _applied(case) == ["started", "completed"]
    assert _refusals() == 4


def test_agent_start_replay_uses_the_immutable_ip_shaped_printer_label():
    case, _, send = _integrated()
    machine = case["machine"]
    machine.name = "192.0.2.10"
    machine.save(update_fields=["name"])
    body = {"event": "started", "external_job_id": "run-ip-label"}
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["machine_name"]) == (200, None, "192.0.2.10")
    machine.name = "Renamed printer"
    machine.save(update_fields=["name"])
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, first.data)
    unchanged(before, signed=True)


def test_agent_replays_the_claimed_consumable_id_after_staff_unlinks_it():
    from apps.machines.models import MachineConsumable
    from apps.machines.services_consumables import unlink_consumable

    case, _, send = _integrated()
    consumable = MachineConsumable.objects.create(
        machine=case["machine"], measurement="grams", label="Printer material", remaining=100)
    body = {**_start_terminal(send), "consumptions": [{"machine_consumable_id": consumable.pk, "quantity": "7.50"}]}
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["outcome"], first.data["state"]) == (
        200, None, "completed", "needs_review")
    assert first.data["consumptions"] == [{
        "machine_consumable": consumable.pk, "machine_consumable_id_snapshot": consumable.pk, "quantity": "7.50"}]
    unlink_consumable(case["machine"], case["actor"], consumable)
    claim = PrinterJob.objects.get(pk=first.data["id"]).consumptions.get()
    assert (claim.machine_consumable_id, claim.machine_consumable_id_snapshot) == (None, consumable.pk)
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.data) == (200, None, first.data)
    unchanged(before, signed=True)


def test_agent_terminal_closes_existing_session_after_staff_completion(monkeypatch):
    from apps.devices import services_integration_reports as reports
    from apps.machines.models import MachineSession
    from apps.machines.service_workflow_actions import complete

    case, row, send = _integrated(auto=True)
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    body = _start_terminal(send)
    session = MachineSession.objects.get(service_request=row, source="device", ended_at__isnull=True)
    claim = reports.claim_result

    def complete_after_claim(*args, **kwargs):
        job, fresh = claim(*args, **kwargs)
        assert (fresh, job.state) == (True, "reported")
        assert complete(row, case["actor"], actual_minutes=13, consumptions=[]).status == "completed"
        return job, fresh

    with monkeypatch.context() as scoped:
        scoped.setattr(reports, "claim_result", complete_after_claim)
        first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "reported")
    row.refresh_from_db()
    session.refresh_from_db()
    assert (row.status, row.actual_minutes) == ("completed", 13)
    assert (session.stop_reason, session.duration_minutes) == ("device", 12)
    assert session.ended_at is not None
    assert MachineSession.objects.filter(service_request=row).count() == 1
    assert _applied(case) == ["started", "completed"]
    for action in ("machine_service.completed", "machine_session.started", "machine_session.stopped"):
        assert AuditLog.objects.filter(makerspace=space, action=action).count() == 1
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)


def test_agent_replays_reported_ack_when_unlinked_consumable_blocks_application(monkeypatch):
    from apps.devices import services_integration_reports as reports
    from apps.devices.services_printer_bindings import update_binding
    from apps.machines.models import MachineConsumable
    from apps.machines.services_consumables import unlink_consumable

    case, row, send = _integrated(auto=True)
    consumable = MachineConsumable.objects.create(
        machine=case["machine"], measurement="grams", label="Printer material", remaining=100)
    body = {**_start_terminal(send), "consumptions": [{"machine_consumable_id": consumable.pk, "quantity": "7.50"}]}
    apply = reports.apply_report

    def switch_off_before_application(principal, job_id):
        update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": False})
        return apply(principal, job_id)

    with monkeypatch.context() as scoped:
        scoped.setattr(reports, "apply_report", switch_off_before_application)
        first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "reported")
    unlink_consumable(case["machine"], case["actor"], consumable)
    job = PrinterJob.objects.get(pk=first.data["id"])
    claim = job.consumptions.get()
    assert (claim.machine_consumable_id, claim.machine_consumable_id_snapshot) == (None, consumable.pk)
    update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": True})
    before = effects(signed=True)
    retry = send(body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)
    row.refresh_from_db()
    assert (row.status, _applied(case)) == ("in_progress", ["started", "completed"])
    assert not AuditLog.objects.filter(makerspace=case["space"], action="machine_service.agent_report_refused").exists()


def test_legacy_device_workflow_failure_replays_needs_review(monkeypatch):
    from apps.devices.services_printer_apply import report_result, workflow

    case, body, send = _printer(auto=True)

    def fail_application(*args, **kwargs):
        raise RuntimeError("legacy workflow failure")

    with monkeypatch.context() as scoped:
        scoped.setattr(workflow, "complete", fail_application)
        job = report_result(case["principal"], case["job"].pk, body)
    original = JobSerializer(job).data
    assert (original["state"], original["applied_at"], original["processed_by"]) == ("needs_review", None, None)
    review = AuditLog.objects.get(action="devices.printer_result_needs_review", target_id=str(job.pk))
    assert (review.actor_id, review.meta["outcome"]) == (None, "workflow_application_failed")
    assert not AuditLog.objects.filter(target_id=str(job.pk), action="devices.printer_result_acknowledged").exists()
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data.get("code"), replay.data) == (200, None, original)
    unchanged(before, signed=True)


def test_direct_claim_leaves_integration_session_and_ack_pending():
    from apps.machines.models import MachineSession
    from tests.devices.printer_helpers import signed_post

    case, row, send = _integrated(auto=True)
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    body = _start_terminal(send)
    job = PrinterJob.objects.get(service_request=row)
    direct_body = {key: value for key, value in body.items() if key != "event"} | {"outcome": body["event"]}
    direct = signed_post(case, f"/api/v1/device/printer-jobs/{job.pk}/result", direct_body)
    assert (direct.status_code, direct.data.get("code"), direct.data["state"]) == (200, None, "applied")
    assert MachineSession.objects.get(service_request=row).ended_at is None
    assert _applied(case) == ["started"]
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data) == (200, None, dict(direct.data))
    session = MachineSession.objects.get(service_request=row)
    assert session.ended_at is not None
    assert (session.stop_reason, session.duration_minutes, _applied(case)) == ("device", 12, ["started", "completed"])
    assert AuditLog.objects.filter(makerspace=space, action="machine_session.stopped").count() == 1
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
    unchanged(before, signed=True)


@pytest.mark.parametrize("start_first,auto", [(True, False), (False, False), (False, True)],
                         ids=["start-first", "completion-first", "applied-completion-first"])
def test_legacy_direct_claim_integration_acknowledges_completion_and_resolves_sessions_once(start_first, auto):
    from apps.devices.principal import DevicePrincipal
    from apps.devices.report_replay import DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_printer_apply import report_result
    from apps.devices.services_printer_jobs import create_job
    from apps.machines.models import MachineSession
    from tests.devices.sim_agent import enable_integrations, integrated_case, started_request

    case = integrated_case("d02-upgrade-direct-claim", enabled=False, auto=auto)
    space = case["space"]
    row = started_request(case)
    job = create_job(case["actor"], space.pk, binding_id=case["binding"].pk,
                     service_request_id=row.pk, external_job_id="legacy-direct-run")
    principal = DevicePrincipal.from_device(case["device"])
    lease = lease_command(principal)
    acknowledge(principal, job.command_id, lease["lease_token"])
    body = {"external_job_id": job.external_job_id, "operation_id": str(uuid4()),
            "actual_minutes": 12, "consumptions": []}
    claim = report_result(principal, job.pk, {**body, "outcome": "completed"})
    state = "applied" if auto else "needs_review"
    assert claim.state == state
    assert not AuditLog.objects.filter(target_id=str(job.pk), action__in=(
        DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING, "devices.printer_result_acknowledged",
        "machine_service.agent_report_applied",
    )).exists()

    enable_integrations(space)
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    sessions = MachineSession.objects.filter(service_request=row, source=MachineSession.Source.DEVICE)
    start = {"event": "started", "external_job_id": job.external_job_id}
    if start_first:
        started = case["agent"].report(row.pk, **start)
        assert (started.status_code, started.data.get("code"), started.data["state"]) == (200, None, "awaiting")
        assert sessions.get().ended_at is None
        assert _applied(case) == ["started"]

    first = case["agent"].report(row.pk, event="completed", **body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, state)
    terminal = AuditLog.objects.get(makerspace=space, target_id=str(job.pk),
                                   action="machine_service.agent_report_applied", meta__event="completed")
    assert terminal.meta["acknowledgement"]["state"] == state
    assert terminal.meta["acknowledgement"]["applied_at"] == first.data["applied_at"]
    if not start_first:
        assert (_applied(case), sessions.count()) == (["completed"], 0)
        before = effects(signed=True)
        malformed = case["agent"].report(row.pk, **start, operation_id=str(uuid4()))
        assert (malformed.status_code, malformed.data["non_field_errors"][0].code) == (400, "invalid")
        unchanged(before, signed=True)
        before = effects(signed=True)
        refused = case["agent"].report(row.pk, **start, operation_id=body["operation_id"])
        assert (refused.status_code, refused.data.get("code")) == (409, "printer_conflict")
        unchanged(before, signed=True)
        before = effects(signed=True)
        replay = case["agent"].report(row.pk, event="completed", **body)
        assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
        unchanged(before, signed=True)
        started = case["agent"].report(row.pk, **start)
        assert (started.status_code, started.data.get("code"), started.data["state"]) == (200, None, "awaiting")
    assert sessions.count() == 1
    session = sessions.get()
    assert session.ended_at is not None
    assert (session.stop_reason, session.duration_minutes) == ("device", 12)
    for action in ("machine_session.started", "machine_session.stopped"):
        assert AuditLog.objects.filter(makerspace=space, action=action).count() == 1
    assert _applied(case) == (["started", "completed"] if start_first else ["completed", "started"])
    before = effects(signed=True)
    replay = case["agent"].report(row.pk, event="completed", **body)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
    unchanged(before, signed=True)
    before = effects(signed=True)
    replay = case["agent"].report(row.pk, **start)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, started.content)
    unchanged(before, signed=True)


def test_first_integration_start_on_an_acknowledged_attachment_validates_the_full_body():
    from rest_framework.test import APIRequestFactory

    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_printer_jobs import create_job
    from apps.devices.views_integrations import DeviceIntegrationJobReportView

    case, row, send = _integrated()
    job = create_job(case["actor"], case["space"].pk, binding_id=case["binding"].pk,
                     service_request_id=row.pk, external_job_id="dispatched-run")
    principal = DevicePrincipal.from_device(case["device"])
    lease = lease_command(principal)
    acknowledge(principal, job.command_id, lease["lease_token"])
    assert _applied(case) == []

    start = {"event": "started", "external_job_id": job.external_job_id}
    invalid = {**start, "actual_minutes": 12}
    before = effects(signed=True)
    refused = send(invalid)
    assert (refused.status_code, refused.data["non_field_errors"][0].code, refused.data) == (
        400, "invalid", {"non_field_errors": ["A started report carries only event and external_job_id."]})
    unchanged(before, signed=True)

    first = send(start)
    assert (first.status_code, first.data.get("code"), first.data["id"]) == (200, None, str(job.pk))
    assert _applied(case) == ["started"]
    before = effects(signed=True)
    refused = send(invalid)
    assert (refused.status_code, refused.data.get("code")) == (409, "printer_conflict")
    unchanged(before, signed=True)

    schema = DeviceIntegrationJobReportView.post.kwargs["schema"]()
    view = DeviceIntegrationJobReportView()
    view.args, view.kwargs = (), {"pk": row.pk}
    view.request = view.initialize_request(APIRequestFactory().post("/"))
    schema.view, schema.method = view, "POST"
    assert schema.get_response_serializers()[409].description == (
        "Report conflicts with the job: job_unknown, job_not_reported_started, job_conflict, job_not_started, "
        "or printer_conflict for extra fields on a start replay, reuse of the run's terminal key on a start, "
        "or a changed terminal payload.")


def test_integration_session_close_accepts_a_staff_close_that_wins_the_lock(monkeypatch):
    from django.db.models import QuerySet

    from apps.machines.models import MachineSession
    from apps.machines.sessions_service import stop

    case, row, send = _integrated(auto=True)
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    body = _start_terminal(send)
    session = MachineSession.objects.get(service_request=row)
    original_first = QuerySet.first
    contenders = []

    def staff_wins(queryset):
        if queryset.model is not MachineSession or contenders or "ended_at" not in str(queryset.query.where):
            return original_first(queryset)
        locked = queryset.query.select_for_update
        stale = None if locked else original_first(queryset)
        contenders.append(locked)
        stop(session, actor=case["actor"], reason=MachineSession.StopReason.STAFF, minutes=13)
        return original_first(queryset) if locked else stale

    with monkeypatch.context() as scoped:
        scoped.setattr(QuerySet, "first", staff_wins)
        first = send(body)
    row.refresh_from_db()
    session.refresh_from_db()
    job = PrinterJob.objects.get(service_request=row)
    assert (first.status_code, first.data.get("code"), first.data) == (200, None, dict(JobSerializer(job).data))
    assert contenders == [True]
    assert (row.status, job.state, session.stop_reason, session.duration_minutes) == ("completed", "applied", "staff", 13)
    assert _applied(case) == ["started", "completed"]
    assert AuditLog.objects.filter(makerspace=space, action="machine_session.stopped").count() == 1
    assert not AuditLog.objects.filter(makerspace=space, action="machine_service.agent_report_refused").exists()
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
    unchanged(before, signed=True)


@pytest.mark.parametrize("scope_change", ["purged", "archived", "rotated", "archived_and_rotated"])
def test_label_replay_conceals_unavailable_command_like_an_unknown_command(scope_change):
    from django.urls import reverse

    from apps.operations.models import QrPrintBatch
    from tests.devices.helpers import enroll
    from tests.devices.helpers_labels import label_case, signed_call

    case = label_case("d02-label-hidden-replay", acknowledged=True)
    route = "devices:device-label-command-result"
    body = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    first = signed_call(case, route, body=body)
    receipt = LabelPrintResult.objects.get(operation_id=body["operation_id"])
    assert (first.status_code, first.data.get("code"), first.data) == (200, None, LabelReceiptSerializer(receipt).data)
    if scope_change == "purged":
        case["batch"].delete()
    if scope_change in ("archived", "archived_and_rotated"):
        case["batch"].status = QrPrintBatch.Status.ARCHIVED
        case["batch"].save(update_fields=["status"])
    if scope_change in ("rotated", "archived_and_rotated"):
        device = case["device"]
        grant = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[device.pk]))
        assert (grant.status_code, grant.data.get("code"), grant.data["purpose"]) == (201, None, "rotate")
        rotated, case["private"], _public = enroll(grant.data)
        assert (rotated.status_code, rotated.data.get("code")) == (200, None)
        device.refresh_from_db()
    before = effects(signed=True)
    replay = signed_call(case, route, body=body)
    assert (replay.status_code, replay.data.get("code"), replay.data) == (
        404, "not_found", {"detail": "Not found.", "code": "not_found"})
    unchanged(before, signed=True)
    before = effects(signed=True)
    missing = signed_call(case, route, body=body, pk=uuid4())
    assert (missing.status_code, missing.data.get("code"), missing.content) == (404, "not_found", replay.content)
    unchanged(before, signed=True)
    before = effects(signed=True)
    malformed = signed_call(case, route, body={})
    # A body is judged before the lookup is answered, so it reads the same whether or not the command exists.
    assert (malformed.status_code, set(malformed.data)) == (400, {"operation_id", "outcome", "result_code"})
    unchanged(before, signed=True)
    before = effects(signed=True)
    unknown = signed_call(case, route, body={}, pk=uuid4())
    assert (unknown.status_code, unknown.content) == (400, malformed.content)
    unchanged(before, signed=True)


def test_fresh_label_result_validates_before_cancelling_an_archived_batch():
    from apps.operations.models import QrPrintBatch
    from tests.devices.helpers_labels import label_case, signed_call

    case = label_case("d02-label-archived-fresh", acknowledged=True)
    label = case["label"]
    case["batch"].status = QrPrintBatch.Status.ARCHIVED
    case["batch"].save(update_fields=["status"])
    route = "devices:device-label-command-result"
    before = effects(signed=True)
    malformed = signed_call(case, route, body={})
    assert (malformed.status_code, {field: errors[0].code for field, errors in malformed.data.items()}) == (
        400, {"operation_id": "required", "outcome": "required", "result_code": "required"})
    unchanged(before, signed=True)
    label.refresh_from_db()
    assert (label.command.status, label.result) == ("acknowledged", "pending")

    body = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    before = effects(signed=True)
    concealed = signed_call(case, route, body=body)  # an archived batch reads as missing and cancels nothing
    assert (concealed.status_code, concealed.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)

    case["batch"].delete()  # only a removed batch is reported gone
    refused = signed_call(case, route, body=body)
    assert (refused.status_code, refused.data.get("code")) == (410, "label_gone")
    label.refresh_from_db()
    assert (label.command.status, label.command.last_error_code, label.result) == (
        "cancelled", "target_unavailable", "failed")
    assert not LabelPrintResult.objects.filter(label_command=label).exists()
    assert AuditLog.objects.filter(makerspace=case["space"], action="devices.label_command_failed").count() == 1


def test_archived_label_conceals_another_live_labels_key_before_cancelling():
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_label_commands import create_label_command
    from apps.operations.models import QrPrintBatch
    from tests.devices.helpers_labels import batch_fixture, label_case, signed_call

    case = label_case("d02-label-archived-key-conflict", acknowledged=True)
    route = "devices:device-label-command-result"
    body = {"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}
    first = signed_call(case, route, body=body)
    receipt = LabelPrintResult.objects.get(operation_id=body["operation_id"])
    assert (first.status_code, first.data.get("code"), first.data, receipt.label_command_id) == (
        200, None, LabelReceiptSerializer(receipt).data, case["label"].pk)

    batch = batch_fixture(case["space"], case["actor"], title="Second label batch")
    label, created = create_label_command(case["actor"], batch.pk, device_id=case["device"].pk, request_id=uuid4())
    lease = lease_command(case["principal"])
    assert (created, lease["label_command_id"]) == (True, label.pk)
    acknowledge(case["principal"], label.command_id, lease["lease_token"])
    batch.status = QrPrintBatch.Status.ARCHIVED
    batch.save(update_fields=["status"])

    before = effects(signed=True)
    refused = signed_call(case, route, pk=label.pk, body=body)
    assert (refused.status_code, refused.data.get("code"), refused.data) == (
        404, "not_found", {"detail": "Not found.", "code": "not_found"})
    unchanged(before, signed=True)
    label.refresh_from_db()
    assert (label.command.status, label.result, label.command.last_error_code) == ("acknowledged", "pending", "")
    assert list(LabelPrintResult.objects.filter(operation_id=body["operation_id"]).values_list("pk", flat=True)) == [receipt.pk]
    assert not LabelPrintResult.objects.filter(label_command=label).exists()


@pytest.mark.parametrize("legacy_acknowledged", [False, True], ids=["interrupted", "already-acknowledged"])
def test_ambiguous_legacy_printer_claim_replays_without_writes_and_staff_can_apply(monkeypatch, legacy_acknowledged):
    from django.urls import reverse

    from apps.devices import services_printer_apply
    from apps.devices.report_replay import DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING, target_audits
    from apps.devices.services_printer_apply import RESULT_ACK_ACTION
    from apps.devices.services_printer_bindings import update_binding
    from apps.devices.services_printer_reports import claim_result

    case, body, send = _printer(auto=True)
    legacy_reply = None
    if legacy_acknowledged:
        def disable_after_claim(principal, job_id, data, **kwargs):
            job, claimed = claim_result(principal, job_id, data, **kwargs)
            assert (claimed, job.state) == (True, "reported")
            update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": False})
            return job, claimed

        with monkeypatch.context() as scoped:
            scoped.setattr(services_printer_apply, "claim_result", disable_after_claim)
            job = services_printer_apply.report_result(case["principal"], case["job"].pk, body)
        legacy_reply = JobSerializer(job).data
        binding = update_binding(case["actor"], case["binding"].pk, {"auto_apply_terminal": True})
        assert binding.auto_apply_terminal is True
    else:
        job, claimed = claim_result(case["principal"], case["job"].pk, body)
        assert claimed is True
    audits = target_audits(job)
    assert (job.state, case["request"].status) == ("reported", "in_progress")
    assert not audits.filter(action__in=(DIRECT_ACK_PENDING, INTEGRATION_ACK_PENDING, RESULT_ACK_ACTION,
        "devices.printer_result_applied", "devices.printer_result_needs_review")).exists()

    before = effects(signed=True)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"],
            first.data["applied_at"], first.data["processed_by"]) == (200, None, "reported", None, None)
    assert first.data == (legacy_reply if legacy_acknowledged else JobSerializer(job).data)
    unchanged(before, signed=True)

    queue = case["client"].get(reverse("devices:admin-printer-job-list", args=[case["space"].pk]))
    assert (queue.status_code, queue.data.get("code"), queue.data["results"]) == (200, None, [first.data])
    approved = case["client"].post(reverse("devices:admin-printer-job-apply", args=[job.pk]), {}, format="json")
    job.refresh_from_db()
    case["request"].refresh_from_db()
    assert (approved.status_code, approved.data.get("code"), approved.data) == (200, None, JobSerializer(job).data)
    assert (job.state, case["request"].status, case["request"].actual_minutes) == ("applied", "completed", 15)
    assert approved.data["applied_at"] is not None and approved.data["processed_by"] == case["actor"].pk
    assert not audits.filter(action=RESULT_ACK_ACTION).exists()
    assert audits.filter(action="devices.printer_result_claimed").count() == 1
    assert audits.get(action="devices.printer_result_applied").actor_id == case["actor"].pk
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
    unchanged(before, signed=True)


def test_legacy_auto_applied_printer_replays_device_application_timestamp():
    from apps.devices.services_printer_apply import report_result

    case, body, send = _printer(auto=True)
    job = report_result(case["principal"], case["job"].pk, body)
    original = JobSerializer(job).data
    assert original["state"] == "applied" and original["applied_at"] is not None
    assert original["processed_by"] is None
    assert AuditLog.objects.filter(target_id=str(job.pk), action="devices.printer_result_applied", actor=None).exists()
    assert not AuditLog.objects.filter(target_id=str(job.pk), action="devices.printer_result_acknowledged").exists()
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data.get("code"), replay.data) == (200, None, original)
    unchanged(before, signed=True)


def test_direct_printer_replays_a_legacy_65_consumable_claim_byte_for_byte(monkeypatch):
    from rest_framework.renderers import JSONRenderer

    from apps.devices import services_printer_reports
    from apps.devices.serializers_printers import ConsumptionSerializer, ResultSerializer
    from apps.devices.services_printer_apply import report_result
    from apps.machines.models import MachineConsumable

    class LegacyResultSerializer(ResultSerializer):
        consumptions = ConsumptionSerializer(many=True, allow_empty=True)

    case, body, send = _printer()
    consumables = MachineConsumable.objects.bulk_create([
        MachineConsumable(machine=case["machine"], measurement="grams", label=f"Material {index}", remaining=100)
        for index in range(65)
    ])
    body["consumptions"] = [{"machine_consumable_id": row.pk, "quantity": "1.00"} for row in consumables]
    before = effects(signed=True)
    fresh = send(body)
    assert (fresh.status_code, fresh.data["consumptions"]["non_field_errors"][0].code) == (400, "max_length")
    unchanged(before, signed=True)

    with monkeypatch.context() as scoped:
        scoped.setattr(services_printer_reports, "ResultSerializer", LegacyResultSerializer)
        job = report_result(case["principal"], case["job"].pk, body)
    original = JobSerializer(job).data
    assert (original["state"], len(original["consumptions"])) == ("needs_review", 65)
    assert not AuditLog.objects.filter(target_id=str(job.pk), action="devices.printer_result_acknowledged").exists()
    before = effects(signed=True)
    replay = send(body)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (
        200, None, JSONRenderer().render(original))
    unchanged(before, signed=True)


def test_printer_measurement_validation_precedes_another_targets_reservation():
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_printer_jobs import create_job
    from tests.devices.printer_helpers import signed_post
    from tests.devices.sim_agent import started_request

    case, body, send = _printer(auto=True)
    first = send(body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")
    row = started_request(case)
    assert row.run_consumable_pool_id is None
    job = create_job(case["actor"], case["space"].pk, binding_id=case["binding"].pk,
                     service_request_id=row.pk, external_job_id="second-run")
    lease = lease_command(case["principal"])
    acknowledge(case["principal"], job.command_id, lease["lease_token"])
    route = f"/api/v1/device/printer-jobs/{job.pk}/result"
    invalid = {**body, "external_job_id": job.external_job_id, "actual_grams": "1.00"}
    before = effects(signed=True)
    refused = signed_post(case, route, invalid)
    assert (refused.status_code, refused.data, refused.data[0].code) == (
        400, ["This request has no reserved consumable pool to reconcile."], "invalid")
    unchanged(before, signed=True)
    before = effects(signed=True)
    fresh = signed_post(case, route, {**invalid, "operation_id": str(uuid4())})
    assert (fresh.status_code, fresh.data[0].code, fresh.content) == (400, "invalid", refused.content)
    unchanged(before, signed=True)


@pytest.mark.parametrize("event", ["started", "completed", "failed"])
@pytest.mark.parametrize("acknowledged", [False, True], ids=["unacknowledged", "acknowledged"])
def test_integration_target_admission_precedes_scope_reservation_and_body_validation(event, acknowledged):
    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_printer_jobs import create_job
    from tests.devices.sim_agent import started_request

    case, _, send = _integrated(auto=True)
    terminal = _start_terminal(send)
    completed = send(terminal)
    assert (completed.status_code, completed.data.get("code"), completed.data["state"]) == (200, None, "applied")

    second = started_request(case)
    job = create_job(case["actor"], case["space"].pk, binding_id=case["binding"].pk,
                     service_request_id=second.pk, external_job_id="run-b")
    if acknowledged:
        principal = DevicePrincipal.from_device(case["device"])
        lease = lease_command(principal)
        acknowledge(principal, job.command_id, lease["lease_token"])
    assert not AuditLog.objects.filter(target_type="devices.printerjob", target_id=str(job.pk),
                                       action="machine_service.agent_report_applied").exists()

    report = ({"event": event, "external_job_id": job.external_job_id} if event == "started"
              else {**terminal, "event": event, "external_job_id": ""})
    # The body is judged before the job's state is answered, so both states refuse these two reports alike.
    field = "non_field_errors" if event == "started" else "external_job_id"
    code = "invalid" if event == "started" else "blank"
    before = effects(signed=True)
    reserved = case["agent"].report(second.pk, **{**report, "operation_id": terminal["operation_id"]})
    assert (reserved.status_code, reserved.data[field][0].code) == (400, code)
    unchanged(before, signed=True)

    before = effects(signed=True)
    fresh = case["agent"].report(second.pk, **{**report, "operation_id": str(uuid4())})
    assert (fresh.status_code, fresh.data[field][0].code, fresh.content) == (400, code, reserved.content)
    unchanged(before, signed=True)

    if not acknowledged:
        clean = ({"event": event, "external_job_id": job.external_job_id} if event == "started"
                 else {**report, "external_job_id": job.external_job_id, "operation_id": str(uuid4())})
        before, refusals = effects(signed=True), _refusals()
        refused = case["agent"].report(second.pk, **clean)
        assert (refused.status_code, refused.data.get("code")) == (409, "job_not_started")
        only_refusal_audit(before, refusals)


@pytest.mark.parametrize("event", ["completed", "failed"])
def test_integration_unclaimed_finished_target_refuses_before_scope_reservation(event):
    from apps.machines.service_workflow_actions import complete
    from tests.devices.sim_agent import started_request

    case, _, send = _integrated(auto=True)
    terminal = _start_terminal(send)
    first = send(terminal)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "applied")

    second = started_request(case)
    agent = case["agent"]
    start = agent.report(second.pk, event="started", external_job_id="run-b")
    assert (start.status_code, start.data.get("code"), start.data["state"]) == (200, None, "awaiting")
    assert complete(second, case["actor"], actual_minutes=13, consumptions=[]).status == "completed"

    report = {**terminal, "event": event, "external_job_id": "run-b"}
    refusals = []
    for key in (terminal["operation_id"], str(uuid4())):
        before, audited = effects(signed=True), _refusals()
        refused = agent.report(second.pk, **{**report, "operation_id": key})
        assert (refused.status_code, refused.data, refused.data[0].code) == (
            400, ["Printer request must be in progress."], "invalid")
        only_refusal_audit(before, audited)
        refusals.append(refused.content)
    assert refusals[0] == refusals[1]

    before = effects(signed=True)
    retry = send(terminal)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)
