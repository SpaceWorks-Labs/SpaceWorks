"""Round 7: signed Device Adapter acks/reports retried with a fresh nonce.

Replay promises read from the implementing services:
- config/ack: the version is the key. Matching outcome and detail replay the
  acknowledgement; either field changing returns operation_conflict.
- jobs/<id>/ack (services_adapter_jobs.py:91-118): the leased command stays
  acknowledged; the same external job id is a no-op, another is 409 external_job_mismatch.
- jobs/<id>/report (services_adapter_jobs.py:172-188): the printer claim keeps the
  terminal operation id + report digest; identical is a no-op, changed is 409 printer_conflict.
- access/offline-decisions: one AdapterAccessLog per operation_id; an identical
  retry returns ``duplicate``.
"""
import time
from uuid import uuid4

import pytest
from django.db.models import QuerySet
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import AdapterAccessLog, PrinterJob
from tests.census.defects_census_D02 import replay_assertion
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


@pytest.mark.parametrize("change", [{"outcome": "rejected"}, {"detail": "bad key"},
                                    {"outcome": "rejected", "detail": "bad key"}])
def test_config_ack_changed_intent_conflicts_without_writing(change):
    case, row = _config()
    body = {"version": row.version, "outcome": "applied", "detail": "ok"}
    first = case["sim"].post("config/ack", body)
    assert (first.status_code, first.data.get("code")) == (200, None)
    before = effects(signed=True)
    changed = case["sim"].post("config/ack", {**body, **change})
    assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")
    row.refresh_from_db()
    assert (row.ack_outcome, row.ack_detail) == ("applied", "ok")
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


def test_job_report_retry_cannot_add_profile_consumption():
    from apps.machines.models_consumable_profiles import MachineTypeConsumable, ServiceRequestConsumableUsage

    case, job, body = _reported()
    profile = MachineTypeConsumable.objects.create(
        makerspace=case["space"], machine_type=case["machine"].machine_type, key="sheet", name="Sheet",
        unit="sheet", record_by=["adapter"])
    path = f"jobs/{job['job_id']}/report"
    body["profile_consumptions"] = []
    first = case["sim"].post(path, body)
    assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "needs_review")
    before = effects(signed=True)
    changed = case["sim"].post(path, {**body, "profile_consumptions": [{"key": profile.key, "quantity": 2}]})
    assert (changed.status_code, changed.data.get("code")) == (409, "printer_conflict")
    assert not ServiceRequestConsumableUsage.objects.filter(definition=profile).exists()
    unchanged(before, signed=True)


def test_job_report_replays_first_needs_review_ack_after_staff_approval():
    case, job, body = _reported()
    path = f"jobs/{job['job_id']}/report"
    first = case["sim"].post(path, body)
    assert (first.status_code, first.data.get("code"), first.data) == (200, None, {
        "job_id": job["job_id"], "state": "needs_review", "operation_id": body["operation_id"]})
    approved = case["client"].post(reverse("devices:admin-printer-job-apply", args=[job["job_id"]]), {}, format="json")
    assert (approved.status_code, approved.data.get("code"), approved.data["state"], approved.data["processed_by"]) == (
        200, None, "applied", case["manager"].pk)
    before = effects(signed=True)
    retry = case["sim"].post(path, body)
    assert (retry.status_code, retry.data.get("code"), retry.content) == (200, None, first.content)
    unchanged(before, signed=True)


@pytest.mark.parametrize("claimed", [False, True], ids=["fresh", "replay"])
def test_job_report_rechecks_integrations_under_tenant_lock(monkeypatch, claimed):
    from apps.devices import printer_access
    from apps.makerspaces.models import Makerspace

    case, job, body = _reported()
    path = f"jobs/{job['job_id']}/report"
    if claimed:
        first = case["sim"].post(path, body)
        assert (first.status_code, first.data.get("code"), first.data["state"]) == (200, None, "needs_review")
    lock = printer_access.lock_printer_tenant
    disabled = sorted(set(case["space"].enabled_features) - {"machines.integrations"})
    attempts = []

    def disable_before_lock(space_id):
        assert "machines.integrations" in Makerspace.objects.get(pk=space_id).enabled_features
        Makerspace.objects.filter(pk=space_id).update(enabled_features=disabled)
        attempts.append(space_id)
        return lock(space_id)

    before = effects(signed=True)
    monkeypatch.setattr(printer_access, "lock_printer_tenant", disable_before_lock)
    refused = case["sim"].post(path, body)
    assert attempts == [case["space"].pk]
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    row = PrinterJob.objects.get(pk=job["job_id"])
    assert (row.reported_at is not None, row.state) == (claimed, "needs_review" if claimed else "awaiting")
    unchanged(before, signed=True)


def _offline():
    case = adapter_case("d02-offline-" + uuid4().hex[:6], caps=("status", "events", "access.cache"))
    item = {"operation_id": str(uuid4()), "binding_id": case["binding_id"], "allowed": False,
            "reason": "unknown_credential", "decided_at": int(time.time()) - 60}
    return case, item


def _hide_wider_claim(monkeypatch, model):
    """Force the insert path and let PostgreSQL report the actual uniqueness collision."""
    original_exists = QuerySet.exists
    monkeypatch.setattr(QuerySet, "exists",
                        lambda queryset: False if queryset.model is model else original_exists(queryset))


@pytest.mark.parametrize("lookup", ["existing", "unique_constraint"])
def test_offline_decision_retry_returns_duplicate_with_one_access_log_row(monkeypatch, lookup):
    case, item = _offline()
    audits = AuditLog.objects.count()
    first = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": item["operation_id"],
                                                                   "result": "stored"}]})
    assert AdapterAccessLog.objects.filter(operation_id=item["operation_id"], offline=True).count() == 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "devices.adapter_offline_decisions_reconciled"]
    before = effects(signed=True)
    if lookup == "unique_constraint":
        _hide_wider_claim(monkeypatch, AdapterAccessLog)
        original_first = QuerySet.first

        def miss_prior(queryset):
            if queryset.model is AdapterAccessLog:
                return None
            return original_first(queryset)

        monkeypatch.setattr(QuerySet, "first", miss_prior)
    replay = case["sim"].post("access/offline-decisions", {"decisions": [item]})
    assert (replay.status_code, replay.data) == (200, {"results": [
        {"operation_id": item["operation_id"], "result": "duplicate"},
    ]})
    unchanged(before, signed=True)


@pytest.mark.parametrize("lookup", ["existing", "unique_constraint"])
def test_offline_decision_replays_legacy_wire_digest(monkeypatch, lookup):
    import hashlib
    import json
    from datetime import datetime, timezone

    case, item = _offline()
    item["binding_id"] = item["binding_id"].upper()
    wire_intent = {key: value for key, value in item.items() if key != "operation_id"}
    legacy_digest = hashlib.sha256(json.dumps(wire_intent, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    AdapterAccessLog.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=case["binding_id"],
        credential_type="nfc", allowed=item["allowed"], reason=item["reason"], offline=True,
        operation_id=item["operation_id"], intent_sha256=legacy_digest,
        created_at=datetime.fromtimestamp(item["decided_at"], tz=timezone.utc),
    )
    misses = []
    original_first = QuerySet.first

    def miss_prior(queryset):
        if queryset.model is AdapterAccessLog:
            misses.append(True)
            return None
        return original_first(queryset)

    if lookup == "unique_constraint":
        monkeypatch.setattr(QuerySet, "first", miss_prior)
        _hide_wider_claim(monkeypatch, AdapterAccessLog)
    path = "access/offline-decisions"
    before = effects(signed=True)
    replay = case["sim"].post(path, {"decisions": [item]})
    assert (replay.status_code, replay.data.get("code"), replay.data) == (
        200, None, {"results": [{"operation_id": item["operation_id"], "result": "duplicate"}]})
    unchanged(before, signed=True)

    before = effects(signed=True)
    refused = case["sim"].post(path, {"decisions": [{**item, "reason": "offline_denied"}]})
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)
    assert len(misses) == (2 if lookup == "unique_constraint" else 0)


def _replace_binding(case, capability):
    from tests.test_machine_service_workflow import machine

    other = machine(case["space"])
    created = case["client"].post(reverse("devices:admin-adapter-binding-create", args=[case["device"].pk]),
                                  {"target_type": "machine", "machine_id": other.pk,
                                   "capabilities": [capability]}, format="json")
    assert (created.status_code, created.data.get("code")) == (201, None)
    deleted = case["client"].delete(reverse("devices:admin-adapter-binding-detail", args=[case["binding_id"]]))
    assert (deleted.status_code, deleted.data) == (204, None)
    return created.data["id"]


def _usage():
    case = adapter_case("d02-usage-" + uuid4().hex[:6], caps=("status", "usage.log"))
    now = int(time.time())
    body = {"operation_id": str(uuid4()), "binding_id": case["binding_id"], "started_at": now - 60,
            "ended_at": now, "active_minutes": 1, "idle_minutes": 0, "outcome": "completed"}
    first = case["sim"].post("usage", body)
    assert (first.status_code, first.data.get("code"), first.data) == (
        200, None, {"operation_id": body["operation_id"], "result": "stored"})
    return case, body


def test_legacy_usage_retry_returns_duplicate_and_preserves_changed_intent_conflict():
    from datetime import datetime, timezone

    from apps.devices.models import AdapterUsageLog

    case = adapter_case("d02-usage-legacy", caps=("status", "usage.log"))
    now = int(time.time())
    operation_id = str(uuid4())
    body = {"operation_id": operation_id, "binding_id": case["binding_id"], "started_at": now - 60,
            "ended_at": now, "active_minutes": 1, "idle_minutes": 0, "outcome": "completed"}
    AdapterUsageLog.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=case["binding_id"], operation_id=operation_id,
        started_at=datetime.fromtimestamp(body["started_at"], tz=timezone.utc),
        ended_at=datetime.fromtimestamp(now, tz=timezone.utc), active_minutes=1, outcome="completed",
    )
    before = effects(signed=True)
    reply = case["sim"].post("usage", body)
    assert (reply.status_code, reply.data) == (200, {"operation_id": operation_id, "result": "duplicate"})
    unchanged(before, signed=True)

    before = effects(signed=True)
    conflict = case["sim"].post("usage", {**body, "outcome": "failed"})
    assert (conflict.status_code, conflict.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)


@pytest.mark.parametrize("lookup", ["existing", "unique_constraint"])
def test_usage_key_on_unbound_target_is_concealed_on_an_authorized_binding(monkeypatch, lookup):
    from apps.devices.models import AdapterUsageLog

    case, body = _usage()
    other = _replace_binding(case, "usage.log")
    assert AdapterUsageLog.objects.get(operation_id=body["operation_id"]).binding_id is None
    original_first = QuerySet.first
    misses = []

    def miss_prior(queryset):
        if queryset.model is AdapterUsageLog:
            misses.append(True)
            return None
        return original_first(queryset)

    if lookup == "unique_constraint":
        monkeypatch.setattr(QuerySet, "first", miss_prior)
        _hide_wider_claim(monkeypatch, AdapterUsageLog)
    before = effects(signed=True)
    refused = case["sim"].post("usage", {**body, "binding_id": other})
    assert (refused.status_code, refused.data.get("code"), refused.data) == (
        404, "not_found", {"detail": "Not found.", "code": "not_found"})
    assert len(misses) == int(lookup == "unique_constraint")
    unchanged(before, signed=True)


@pytest.mark.parametrize("lookup", ["existing", "unique_constraint"])
def test_offline_key_on_unbound_target_is_concealed_in_both_lookups(monkeypatch, lookup):
    case, item = _offline()
    path = "access/offline-decisions"
    first = case["sim"].post(path, {"decisions": [item]})
    assert (first.status_code, first.data.get("code"), first.data) == (
        200, None, {"results": [{"operation_id": item["operation_id"], "result": "stored"}]})
    other = _replace_binding(case, "access.cache")
    assert AdapterAccessLog.objects.get(operation_id=item["operation_id"]).binding_id is None
    original_first = QuerySet.first
    misses = []

    def miss_prior(queryset):
        if queryset.model is AdapterAccessLog:
            misses.append(True)
            return None
        return original_first(queryset)

    if lookup == "unique_constraint":
        monkeypatch.setattr(QuerySet, "first", miss_prior)
        _hide_wider_claim(monkeypatch, AdapterAccessLog)
    before = effects(signed=True)
    refused = case["sim"].post(path, {"decisions": [{**item, "binding_id": other}]})
    assert (refused.status_code, refused.data.get("code"), refused.data) == (
        404, "not_found", {"detail": "Not found.", "code": "not_found"})
    assert len(misses) == int(lookup == "unique_constraint")
    unchanged(before, signed=True)

    # A malformed decision on a target the device does not hold keeps its field diagnostic (the adapter
    # contract). It is concealed because the answer is the same for a removed binding, an unknown one, a used
    # operation ID and a new one, and no receipt is read.
    answers = set()
    for binding_id in (item["binding_id"], str(uuid4())):
        for operation_id in (item["operation_id"], str(uuid4())):
            before = effects(signed=True)
            invalid = case["sim"].post(path, {"decisions": [{
                **item, "binding_id": binding_id, "operation_id": operation_id, "allowed": "yes"}]})
            answers.add((invalid.status_code, invalid.content))
            unchanged(before, signed=True)
    assert len(answers) == 1 and next(iter(answers))[0] == 400, answers
    assert len(misses) == int(lookup == "unique_constraint")


def test_usage_changed_range_conflicts_and_fresh_invalid_range_is_rejected():
    case, body = _usage()
    backwards = {**body, "ended_at": body["started_at"] - 1}
    before = effects(signed=True)
    refused = case["sim"].post("usage", backwards)
    assert (refused.status_code, refused.data.get("code"), refused.data) == (
        409, "operation_conflict", {"detail": "This operation ID was already used.", "code": "operation_conflict"})
    unchanged(before, signed=True)
    before = effects(signed=True)
    fresh = case["sim"].post("usage", {**backwards, "operation_id": str(uuid4())})
    assert (fresh.status_code, fresh.data.get("code"), fresh.data) == (
        400, "invalid_range", {"detail": "ended_at is before started_at.", "code": "invalid_range"})
    unchanged(before, signed=True)


@pytest.mark.parametrize("lookup", ["existing", "miss_then_found", "unique_constraint"])
def test_usage_replay_rejects_an_explicit_null_stop_reason(monkeypatch, lookup):
    from apps.devices import services_adapter_sessions
    from apps.devices.models import AdapterUsageLog

    case, body = _usage()
    invalid = {**body, "stop_reason": None}
    before = effects(signed=True)
    fresh = case["sim"].post("usage", {**invalid, "operation_id": str(uuid4())})
    assert (fresh.status_code, fresh.data.get("code"), fresh.data["errors"]) == (
        400, "invalid_payload", ["$.stop_reason: expected string"])
    unchanged(before, signed=True)

    original_first = QuerySet.first
    original_check = services_adapter_sessions.check
    misses, skipped = [], []

    def miss_prior(queryset):
        if queryset.model is AdapterUsageLog:
            misses.append(True)
            return None
        return original_first(queryset)

    def allow_insert_to_collide(schema, value, **kwargs):
        # Model an insert that passed fresh validation. The real unique constraint then
        # rolls it back, and recovery must validate the original payload on its own.
        if schema is services_adapter_sessions.LOG and not skipped:
            skipped.append(True)
            value = {key: item for key, item in value.items() if key != "stop_reason"}
        return original_check(schema, value, **kwargs)

    with monkeypatch.context() as scoped:
        if lookup != "existing":
            scoped.setattr(QuerySet, "first", miss_prior)
        if lookup == "unique_constraint":
            scoped.setattr(services_adapter_sessions, "check", allow_insert_to_collide)
            _hide_wider_claim(scoped, AdapterUsageLog)
        before = effects(signed=True)
        refused = case["sim"].post("usage", invalid)
    assert (refused.status_code, refused.data.get("code"), refused.data) == (
        409, "operation_conflict", {"detail": "This operation ID was already used.", "code": "operation_conflict"})
    assert (len(misses), len(skipped)) == (int(lookup != "existing"), int(lookup == "unique_constraint"))
    unchanged(before, signed=True)


def _live_adapter_session():
    from datetime import timedelta

    from django.utils import timezone

    from apps.machines.models import MachineSession
    from tests.parity_0120.adapter_api.adapter_case import plain_member

    case = adapter_case("d02-stop-" + uuid4().hex[:6], caps=("status", "session.stop"))
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    member = plain_member("d02-stop-member-" + uuid4().hex[:6], space)
    session = MachineSession.objects.create(
        makerspace=space, machine=case["machine"], machine_type=case["machine"].machine_type, member=member,
        source="device", started_at=timezone.now() - timedelta(minutes=10), device_job_ref=f"adapter:{case['device'].pk}")
    return case, session


def _stopped_session():
    case, session = _live_adapter_session()
    path = f"sessions/{session.pk}/stop"
    body = {"reason": "member", "active_minutes": 10}
    first = case["sim"].post(path, body)
    assert (first.status_code, first.data.get("code"), first.data) == (
        200, None, {"session_id": session.pk, "stopped": True, "minutes": 10})
    return case, path, body


@pytest.mark.parametrize("operation", ["start", "stop"])
def test_adapter_session_takes_the_shared_pii_fence_before_the_tenant_row(operation):
    from django.db import connection

    from apps.devices.models import DeviceRequestNonce
    from apps.makerspaces.models import Makerspace

    if operation == "start":
        case = adapter_case("d02-session-start-fence", caps=("status", "access.authorize", "session.start"))
        space = case["space"]
        space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
        space.save(update_fields=["enabled_features"])
        path = "sessions/start"
        body = {"binding_id": case["binding_id"], "credential": {"type": "nfc", "value": "04A1B2C3D4"}}
        expected = {"allowed": False, "decision": "denied", "reason": "unknown_credential"}
    else:
        case, session = _live_adapter_session()
        path = f"sessions/{session.pk}/stop"
        body = {"reason": "member", "active_minutes": 10}
        expected = {"session_id": session.pk, "stopped": True, "minutes": 10}

    locks = []

    def observe(execute, sql, params, many, context):
        if f'INSERT INTO "{DeviceRequestNonce._meta.db_table}"' in sql:
            locks.append("nonce")
        elif "pii_assert_mapped_write_allowed" in sql:
            locks.append("shared PII fence")
        elif f'FROM "{Makerspace._meta.db_table}"' in sql and ("FOR UPDATE" in sql or "FOR NO KEY UPDATE" in sql):
            locks.append("makerspace row")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(observe):
        result = case["sim"].post(path, body)
    assert (result.status_code, result.data.get("code"), result.data) == (200, None, expected)
    # Authentication claims the nonce in its own transaction. The first
    # report lock after it must be the PII fence, before locking the tenant row.
    nonce, = [index for index, step in enumerate(locks) if step == "nonce"]
    assert locks[nonce + 1:nonce + 3] == ["shared PII fence", "makerspace row"], locks


def test_session_stop_replay_conceals_retired_machine_with_binding_intact():
    from apps.devices.models import AdapterBinding
    from apps.machines.models import Machine

    case, path, body = _stopped_session()
    Machine.objects.filter(pk=case["machine"].pk).update(is_active=False)
    assert AdapterBinding.objects.filter(pk=case["binding_id"], enabled=True).exists()
    before = effects(signed=True)
    refused = case["sim"].post(path, body)
    assert (refused.status_code, refused.data.get("code"), refused.data) == (
        404, "not_found", {"detail": "Not found.", "code": "not_found"})
    unchanged(before, signed=True)


def test_stop_conflicts_on_changed_minutes_and_declares_both_stop_conflicts():
    from rest_framework.test import APIRequestFactory

    from apps.devices.views_adapter import AdapterSessionStopView

    case, path, body = _stopped_session()
    before = effects(signed=True)
    changed = case["sim"].post(path, {**body, "active_minutes": 11})
    assert (changed.status_code, changed.data.get("code"), changed.data) == (
        409, "operation_conflict", {"detail": "This operation ID was already used.", "code": "operation_conflict"})
    unchanged(before, signed=True)

    schema = AdapterSessionStopView.post.kwargs["schema"]()
    view = AdapterSessionStopView()
    view.args, view.kwargs = (), {}
    view.request = view.initialize_request(APIRequestFactory().post("/"))
    schema.view, schema.method = view, "POST"
    assert schema.get_response_serializers()[409].description == (
        "session_closed, or operation_conflict for a changed stop retry.")


@pytest.mark.parametrize("lookup", ["existing", "unique_constraint"])
def test_offline_decision_changed_under_the_same_key_is_a_typed_conflict(monkeypatch, lookup):
    case, item = _offline()
    assert case["sim"].post("access/offline-decisions", {"decisions": [item]}).status_code == 200
    before = effects(signed=True)
    misses = []
    if lookup == "unique_constraint":
        _hide_wider_claim(monkeypatch, AdapterAccessLog)
        original_first = QuerySet.first

        def miss_prior(queryset):
            if queryset.model is AdapterAccessLog:
                misses.append(True)
                return None
            return original_first(queryset)

        monkeypatch.setattr(QuerySet, "first", miss_prior)
    refused = case["sim"].post("access/offline-decisions", {"decisions": [{**item, "allowed": True,
                                                                           "reason": "ok"}]})
    assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
    assert len(misses) == int(lookup == "unique_constraint")
    unchanged(before, signed=True)


def test_later_invalid_offline_decision_matches_with_reserved_or_unused_first_key(monkeypatch):
    case, item = _offline()
    path = "access/offline-decisions"
    stored = case["sim"].post(path, {"decisions": [item]})
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    first = {**item, "binding_id": _replace_binding(case, "access.cache")}
    second = {**first, "operation_id": str(uuid4()), "allowed": "yes"}
    unused = {**first, "operation_id": str(uuid4())}
    original_create = QuerySet.create

    def prohibit_decision_insert(queryset, **values):
        assert queryset.model is not AdapterAccessLog, "The entire batch must be validated before the first insert"
        return original_create(queryset, **values)

    monkeypatch.setattr(QuerySet, "create", prohibit_decision_insert)
    responses = []
    for candidate in (first, unused):
        before = effects(signed=True)
        response = case["sim"].post(path, {"decisions": [candidate, second]})
        assert (response.status_code, response.data.get("code")) == (400, "invalid_payload")
        unchanged(before, signed=True)
        responses.append(response.content)
    assert responses[0] == responses[1]
