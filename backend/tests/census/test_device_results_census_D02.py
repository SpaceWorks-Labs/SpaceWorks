"""Round 7: signed device result/report retries (label, printer, integrated agent).

Each writer's own replay promise, read from its implementing code:
- label result (services_label_results.py:29-40): a stored ``LabelPrintResult``
  keyed by (makerspace, operation_id) is returned for the identical payload; a
  changed outcome under the same key is ``409 label_conflict``.
- printer result (services_printer_reports.py:58-61): a reported job keeps its
  ``terminal_operation_id`` + ``report_sha256``; the identical report is a no-op,
  any other is ``409 printer_conflict``.
- integrated agent report (services_integration_reports.py): ``started`` with the
  same external job id returns the live job; a different run is ``409 job_conflict``;
  terminal reports ride the printer claim above.
Every retry is a fresh signed request (one new transport nonce, asserted by the
signed effect snapshot); no domain, money, audit or outbound row may change.
"""
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.devices.models import LabelPrintResult, PrinterJob
from apps.devices.serializers_labels import LabelReceiptSerializer
from apps.devices.serializers_printers import JobSerializer
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, fresh_nonce, unchanged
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


def _printer():
    from tests.devices.printer_helpers import printer_case, result_payload, signed_post
    case = printer_case("d02-printer-result-" + uuid4().hex[:6], leased=True)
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


def _integrated():
    from tests.devices.sim_agent import integrated_case, started_request
    case = integrated_case("d02-agent-" + uuid4().hex[:6])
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
    with replay_assertion():
        # services_integration_reports.py:69 audits every accepted report, also an
        # identical retry the job already holds (exactly-once audit, COMMON).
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
    audits = AuditLog.objects.count()
    refused = send(changed)
    assert (refused.status_code, refused.data.get("code")) == (409, code)
    # The refusal is itself audited exactly once (services_integration_reports.py:66-67);
    # every other table, including the job, the request and money, is unchanged.
    rows = list(AuditLog.objects.order_by("pk")[audits:].values("action", "meta__event", "meta__code"))
    assert rows == [{"action": "machine_service.agent_report_refused", "meta__event": changed["event"],
                     "meta__code": code}]
    after = effects(signed=True)
    fresh_nonce(before, after)
    assert {label: value for label, value in after.items() if label != "audit.AuditLog"} == {
        label: value for label, value in before.items() if label != "audit.AuditLog"}
    assert after.callbacks == before.callbacks
