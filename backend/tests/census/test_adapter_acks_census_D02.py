"""Round 7: signed Device Adapter acks/reports retried with a fresh nonce.

Replay promises read from the implementing services:
- config/ack (services_adapter_config.py:69-81): the version is the key; the first
  acknowledgement is stored once and every later ack answers that STORED outcome.
- jobs/<id>/ack (services_adapter_jobs.py:91-118): the leased command stays
  acknowledged; the same external job id is a no-op, another is 409 external_job_mismatch.
- jobs/<id>/report (services_adapter_jobs.py:172-188): the printer claim keeps the
  terminal operation id + report digest; identical is a no-op, changed is 409 printer_conflict.
- access/offline-decisions (services_adapter_offline.py:120-166): one AdapterAccessLog
  per operation_id; an identical retry answers ``duplicate`` (the events precedent).
"""
import time
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import AdapterAccessLog, AdapterConfigVersion, PrinterJob
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_audit]
CASES = {
    "apps.devices.views_adapter_media.AdapterConfigAckView:POST": "config",
    "apps.devices.views_adapter_more.AdapterJobAckView:POST": "job-ack",
    "apps.devices.views_adapter_more.AdapterJobReportView:POST": "job-report",
    "apps.devices.views_adapter_media.AdapterOfflineDecisionsView:POST": "offline",
}
JOB_CAPS = ("status", "events", "control", "safety", "job.dispatch", "file.fetch")


def _config():
    from apps.devices.services_adapter_config import push
    case = adapter_case("d02-config-" + uuid4().hex[:6], extra=("config.push",))
    row = push(case["manager"], case["device"].pk, {"poll_seconds": 30})
    return case, row


def test_config_ack_retry_returns_the_stored_acknowledgement():
    case, row = _config()
    body = {"version": row.version, "outcome": "applied", "detail": "ok"}
    first = case["sim"].post("config/ack", body)
    assert (first.status_code, first.data) == (200, {"version": row.version, "outcome": "applied"})
    row.refresh_from_db()
    assert (row.ack_outcome, row.ack_detail) == ("applied", "ok") and row.acked_at is not None
    assert AuditLog.objects.filter(action="devices.adapter_config_acked", makerspace=case["space"]).count() == 1
    before = effects(signed=True)
    replay = case["sim"].post("config/ack", body)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before, signed=True)


def test_config_ack_changed_outcome_answers_the_stored_outcome_without_writing():
    # The version is a first-writer-wins natural key: the response carries the
    # STORED outcome, so the adapter sees its changed ack was not applied.
    case, row = _config()
    body = {"version": row.version, "outcome": "applied", "detail": "ok"}
    assert case["sim"].post("config/ack", body).status_code == 200
    before = effects(signed=True)
    changed = case["sim"].post("config/ack", {**body, "outcome": "rejected", "detail": "bad key"})
    assert (changed.status_code, changed.data) == (200, {"version": row.version, "outcome": "applied"})
    assert AdapterConfigVersion.objects.get(pk=row.pk).ack_outcome == "applied"
    unchanged(before, signed=True)


def _dispatched():
    from tests.test_machine_service_workflow import in_progress
    case = adapter_case("d02-job-" + uuid4().hex[:6], caps=JOB_CAPS)
    row = in_progress(case["space"], actor=case["manager"], target=case["machine"])
    created = case["client"].post(reverse("devices:admin-adapter-job-create", args=[case["binding_id"]]),
                                  {"service_request_id": row.pk}, format="json")
    assert created.status_code == 201, created.data
    leased = case["sim"].post("jobs/lease")
    assert leased.status_code == 200 and leased.data["job"], leased.data
    return case, leased.data["job"]


def test_job_ack_retry_is_a_no_op_on_the_bound_run():
    case, job = _dispatched()
    body = {"lease_token": job["lease_token"], "external_job_id": "vendor-d02"}
    first = case["sim"].post(f"jobs/{job['job_id']}/ack", body)
    assert (first.status_code, first.data) == (200, {"job_id": job["job_id"], "status": "acknowledged"})
    assert PrinterJob.objects.get(pk=job["job_id"]).external_job_id == "vendor-d02"
    before = effects(signed=True)
    replay = case["sim"].post(f"jobs/{job['job_id']}/ack", body)
    assert (replay.status_code, replay.data) == (200, first.data)
    unchanged(before, signed=True)


def test_job_ack_changed_external_run_is_a_typed_conflict():
    case, job = _dispatched()
    body = {"lease_token": job["lease_token"], "external_job_id": "vendor-d02"}
    assert case["sim"].post(f"jobs/{job['job_id']}/ack", body).status_code == 200
    before = effects(signed=True)
    refused = case["sim"].post(f"jobs/{job['job_id']}/ack", {**body, "external_job_id": "vendor-other"})
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "external_job_mismatch")
        unchanged(before, signed=True)


def _reported():
    case, job = _dispatched()
    acked = case["sim"].post(f"jobs/{job['job_id']}/ack", {"lease_token": job["lease_token"],
                                                           "external_job_id": "vendor-d02"})
    assert acked.status_code == 200, acked.data
    body = {"operation_id": str(uuid4()), "outcome": "completed", "actual_minutes": 12, "consumptions": []}
    return case, job, body


def test_job_report_retry_is_a_no_op_on_the_claimed_report():
    case, job, body = _reported()
    first = case["sim"].post(f"jobs/{job['job_id']}/report", body)
    row = PrinterJob.objects.get(pk=job["job_id"])
    assert (first.status_code, first.data) == (200, {"job_id": job["job_id"], "state": row.state,
                                                     "operation_id": body["operation_id"]})
    assert (str(row.terminal_operation_id), row.actual_minutes) == (body["operation_id"], 12)
    before = effects(signed=True)
    replay = case["sim"].post(f"jobs/{job['job_id']}/report", body)
    with replay_assertion():
        assert (replay.status_code, replay.data) == (200, first.data)
        unchanged(before, signed=True)


def test_job_report_changed_report_under_the_same_key_is_a_typed_conflict():
    case, job, body = _reported()
    assert case["sim"].post(f"jobs/{job['job_id']}/report", body).status_code == 200
    before = effects(signed=True)
    refused = case["sim"].post(f"jobs/{job['job_id']}/report", {**body, "actual_minutes": 99})
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "printer_conflict")
        unchanged(before, signed=True)


def _offline():
    case = adapter_case("d02-offline-" + uuid4().hex[:6], caps=("status", "events", "access.cache"))
    item = {"operation_id": str(uuid4()), "binding_id": case["binding_id"], "allowed": False,
            "reason": "unknown_credential", "decided_at": int(time.time()) - 60}
    return case, item


def test_offline_decision_retry_is_a_duplicate_with_one_access_log_row():
    case, item = _offline()
    audits = AuditLog.objects.count()
    first = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": item["operation_id"],
                                                                   "result": "stored"}]})
    assert AdapterAccessLog.objects.filter(operation_id=item["operation_id"], offline=True).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "devices.adapter_offline_decisions_reconciled"]
    before = effects(signed=True)
    replay = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (replay.status_code, replay.data) == (200, {"results": [{"operation_id": item["operation_id"],
                                                                    "result": "duplicate"}]})
    unchanged(before, signed=True)


def test_offline_decision_changed_under_the_same_key_is_a_typed_conflict():
    case, item = _offline()
    assert case["sim"].post("access/offline-decisions", {"decisions": [item]}).status_code == 200
    before = effects(signed=True)
    refused = case["sim"].post("access/offline-decisions", {"decisions": [{**item, "allowed": True,
                                                                           "reason": "ok"}]})
    with replay_assertion():
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before, signed=True)
