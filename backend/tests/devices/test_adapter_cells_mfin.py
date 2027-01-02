"""MACH-FINISH: live cells of the signed adapter routes, by URL name with exact outcomes (parity suites cover the same flows)."""
import time
import uuid

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.devices.models import AdapterAccessLog, AdapterCommand, AdapterEvent, AdapterStatus, AdapterUsageLog
from tests.devices.adapter_named_mfin import call
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched

pytestmark = pytest.mark.django_db(transaction=True)


def test_command_lease_hands_over_one_command_and_ack_closes_it_once():
    case = adapter_case("mfin-cmd")
    queued = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
                                 {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert queued.status_code == 201, queued.data
    leased = call(case, "devices:device-adapter-command-lease")
    assert leased.status_code == 200
    command = leased.data["command"]
    assert (command["command"], command["capability"]) == ("pause", "control")
    assert call(case, "devices:device-adapter-command-lease").data["command"] is None
    handed = AuditLog.objects.get(action="devices.adapter_command_leased")  # the empty lease adds none
    assert handed.actor_id is None and handed.meta["command_id"] == command["command_id"]
    assert command["lease_token"] not in str(handed.meta)
    wrong = call(case, "devices:device-adapter-command-ack", [command["command_id"]], {"lease_token": "x" * 40, "outcome": "failed"})
    assert (wrong.status_code, wrong.data["code"]) == (409, "lease_mismatch")
    body = {"lease_token": command["lease_token"], "outcome": "succeeded"}
    ack = call(case, "devices:device-adapter-command-ack", [command["command_id"]], body)
    assert (ack.status_code, ack.data["status"]) == (200, "succeeded")
    assert call(case, "devices:device-adapter-command-ack", [command["command_id"]], body).status_code == 200
    assert AdapterCommand.objects.get(pk=command["command_id"]).status == "succeeded"


def test_status_is_stored_once_then_a_repeat_is_stale():
    case = adapter_case("mfin-status")
    item = {"binding_id": case["binding_id"], "observed_at": int(time.time()) - 30, "state": "running", "progress_percent": 12}
    first = call(case, "devices:device-adapter-status", body={"items": [item]})
    assert (first.status_code, first.data["results"][0]["result"]) == (200, "stored")
    assert AdapterStatus.objects.get(binding_id=case["binding_id"]).state == "running"
    assert call(case, "devices:device-adapter-status", body={"items": [item]}).data["results"][0]["result"] == "stale"


def test_events_are_stored_once_and_a_repeat_is_a_duplicate():
    case = adapter_case("mfin-events")
    event = {"operation_id": str(uuid.uuid4()), "binding_id": case["binding_id"], "type": "maintenance.fault",
             "observed_at": int(time.time()), "data": {"code": "hotend_clog", "severity": "fault", "detail": "clog"}}
    first = call(case, "devices:device-adapter-events", body={"events": [event]})
    second = call(case, "devices:device-adapter-events", body={"events": [event]})
    assert (first.status_code, first.data["results"][0]["result"]) == (200, "stored")
    assert second.data["results"][0]["result"] == "duplicate"
    assert AdapterEvent.objects.filter(binding_id=case["binding_id"]).count() == 1


def test_usage_is_stored_once_a_repeat_is_a_duplicate_and_a_backwards_window_is_a_400():
    case = adapter_case("mfin-usage")
    now = int(time.time())
    body = {"operation_id": str(uuid.uuid4()), "binding_id": case["binding_id"], "started_at": now - 600, "ended_at": now,
            "active_minutes": 8, "idle_minutes": 2, "outcome": "completed"}
    first = call(case, "devices:device-adapter-usage", body=body)
    assert (first.status_code, first.data.get("code"), first.data["result"]) == (200, None, "stored")
    retry = call(case, "devices:device-adapter-usage", body=body)
    assert (retry.status_code, retry.data) == (200, {"operation_id": body["operation_id"], "result": "duplicate"})
    changed = call(case, "devices:device-adapter-usage", body={**body, "stop_reason": "member"})
    assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")
    assert AdapterUsageLog.objects.count() == 1
    bad = call(case, "devices:device-adapter-usage", body={**body, "operation_id": str(uuid.uuid4()), "ended_at": now - 900})
    assert (bad.status_code, bad.data.get("code")) == (400, "invalid_range")


def test_access_authorize_admits_an_active_member_and_names_the_reason_for_a_lapsed_one():
    case = adapter_case("mfin-door", caps=("status", "events"), extra=("access.authorize", "door.access"))
    door = case["client"].post(reverse("devices:admin-adapter-binding-create", args=[case["device"].pk]), {
        "target_type": "door", "external_ref": "front", "capabilities": ["access.authorize", "door.access"]}, format="json")
    assert door.status_code == 201, door.data
    member = plain_member("mfin-door-m", case["space"])
    made = case["client"].post(reverse("devices:admin-adapter-credentials", args=[case["space"].pk]),
                               {"user_id": member.pk, "kind": "nfc", "secret": "04A1B2C3D4"}, format="json")
    assert made.status_code == 201, made.data
    body = {"binding_id": door.data["id"], "credential": {"type": "nfc", "value": "04A1B2C3D4"}}
    admitted = call(case, "devices:device-adapter-access", body=body)
    assert (admitted.status_code, admitted.data["allowed"]) == (200, True)
    unknown = call(case, "devices:device-adapter-access", body={**body, "credential": {"type": "nfc", "value": "DEADBEEF"}})
    assert (unknown.data["allowed"], unknown.data["reason"]) == (False, "unknown_credential")
    from apps.makerspaces.models import MakerspaceMembership
    MakerspaceMembership.objects.filter(makerspace=case["space"], user=member).update(status="revoked")
    lapsed = call(case, "devices:device-adapter-access", body=body)
    assert (lapsed.data["allowed"], lapsed.data["reason"]) == (False, "membership_required")
    assert AdapterAccessLog.objects.filter(binding_id=door.data["id"]).count() == 3


def test_job_lease_ack_and_progress_walk_a_dispatched_job():
    case = dispatched("mfin-job")
    leased = call(case, "devices:device-adapter-job-lease")
    assert leased.status_code == 200 and leased.data["job"], leased.data
    job = leased.data["job"]
    handed = AuditLog.objects.get(action="devices.command_leased")
    assert handed.actor_id is None and handed.meta["printer_job_id"] == job["job_id"]
    assert job["lease_token"] not in str(handed.meta)
    wrong = call(case, "devices:device-adapter-job-ack", [job["job_id"]], {"lease_token": "x" * 40, "external_job_id": "v1"})
    # 4b226822e services_adapter_jobs.py:97-103 delegates to the generic lease check.
    assert (wrong.status_code, wrong.data["code"]) == (409, "printer_conflict"), (wrong.status_code, wrong.data)
    acked = call(case, "devices:device-adapter-job-ack", [job["job_id"]],
                 {"lease_token": job["lease_token"], "external_job_id": "vendor-1"})
    assert acked.status_code == 200, acked.data
    progress = call(case, "devices:device-adapter-job-progress", [job["job_id"]], {"progress_percent": 40})
    assert progress.status_code == 200, progress.data
    assert call(case, "devices:device-adapter-job-lease").data["job"] is None
