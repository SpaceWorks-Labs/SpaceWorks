"""Real signed HTTP retries: fresh nonce, same operation UUID, one domain effect."""
from copy import deepcopy
import time
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.devices import adapter_access, services_adapter_status
from apps.devices.models import AdapterEvent, AdapterUsageLog, Device, DeviceRequestNonce
from apps.machines.models import MachineErrorLog
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
from tests.census.test_adapter_acks_census_D02 import _replace_binding
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_audit]
CASES = {
    "apps.devices.views_adapter.AdapterEventsView:POST": "events",
    "apps.devices.views_adapter.AdapterUsageLogView:POST": "usage",
}


# The world is built per test on committed rows: a world built inside one long transaction keeps its
# source-gate advisory locks (apps/tenant_migration/gate_locks.py) until the module ends, and the census
# dispatch guard (conftest.py) refuses every request made under them.
@pytest.fixture
def adapter_world():
    with seed_context(transactional=True):
        yield adapter_case("census-d02-adapter")


def payload(world, operation):
    key, now = str(uuid4()), int(time.time())
    if operation == "events":
        item = {"operation_id": key, "binding_id": world["binding_id"], "type": "maintenance.fault",
                "observed_at": now, "data": {"code": "d02_fault", "severity": "fault", "detail": "Original"}}
        changed = deepcopy(item)
        changed["data"]["detail"] = "Changed intent"
        return key, {"events": [item]}, {"events": [changed]}, AdapterEvent
    item = {"operation_id": key, "binding_id": world["binding_id"], "started_at": now - 60, "ended_at": now,
            "active_minutes": 1, "idle_minutes": 0, "outcome": "completed"}
    return key, item, {**item, "outcome": "failed"}, AdapterUsageLog


@pytest.mark.parametrize("contract", sorted(CASES))
def test_same_operation_has_one_effect_and_the_documented_duplicate_result(adapter_world, contract):
    operation = CASES[contract]
    key, body, _, model = payload(adapter_world, operation)
    nonces = DeviceRequestNonce.objects.count()
    audits = AuditLog.objects.count()
    faults = MachineErrorLog.objects.count()
    first = adapter_world["sim"].post(operation, body)
    expected = {"operation_id": key, "result": "stored"}
    assert first.status_code == 200, first.data
    assert first.data == ({"results": [expected]} if operation == "events" else expected)
    assert model.objects.filter(operation_id=key).count() == 1
    if operation == "usage":
        assert AuditLog.objects.filter(action="devices.adapter_usage_logged").count() == 1
        assert AuditLog.objects.count() == audits + 1
    else:
        assert MachineErrorLog.objects.count() == faults + 1
    assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == [
        "machine.error_logged" if operation == "events" else "devices.adapter_usage_logged"]
    before = effects(signed=True)
    second = adapter_world["sim"].post(operation, body)
    assert (second.status_code, second.data.get("code")) == (200, None)
    if operation == "events":
        assert second.data == {"results": [{**expected, "result": "duplicate"}]}
    else:
        assert second.data == {**expected, "result": "duplicate"}
    assert model.objects.filter(operation_id=key).count() == 1
    assert DeviceRequestNonce.objects.count() == nonces + 2
    unchanged(before, signed=True)


@pytest.mark.parametrize("contract", [
    pytest.param("apps.devices.views_adapter.AdapterEventsView:POST"),
    pytest.param("apps.devices.views_adapter.AdapterUsageLogView:POST"),
])
def test_changed_body_under_the_same_operation_is_a_typed_conflict(adapter_world, contract):
    operation = CASES[contract]
    key, body, changed, model = payload(adapter_world, operation)
    first = adapter_world["sim"].post(operation, body)
    assert first.status_code == 200, first.data
    assert model.objects.filter(operation_id=key).count() == 1
    before = effects(signed=True)
    conflict = adapter_world["sim"].post(operation, changed)
    with replay_assertion():
        assert (conflict.status_code, conflict.data.get("code")) == (409, "operation_conflict")
        unchanged(before, signed=True)


@pytest.mark.parametrize("path,feature", [
    ("status", "machines.integrations"),
    ("events", "machines.integrations"),
    ("events", adapter_access.DETECTIONS_SWITCH),
])
def test_disabled_signed_batch_conceals_nul_payload(adapter_world, path, feature):
    space = adapter_world["space"]
    space.enabled_features = [key for key in space.enabled_features if key != feature]
    space.save(update_fields=["enabled_features"])
    if path == "status":
        body = {"items": [{"error_detail": "bad\x00"}]}
    else:
        event_type = "detection.reported" if feature == adapter_access.DETECTIONS_SWITCH else "adapter.note"
        body = {"events": [{"type": event_type, "data": {"message": "bad\x00"}}]}
    before = effects(signed=True)
    response = adapter_world["sim"].post(path, body)
    # Unstorable text is refused at the input boundary, whatever the switch says (report_replay, class S).
    assert (response.status_code, response.data.get("code")) == (400, "invalid_payload")
    unchanged(before, signed=True)


@pytest.mark.parametrize("path,feature,caps", [
    ("status", adapter_access.DIAGNOSTICS_SWITCH, ("status", "detection.report")),  # a binding needs one capability
    ("events", adapter_access.DETECTIONS_SWITCH, ("status", "detection.report")),
    ("sessions/start", "machines.sessions", ("status", "session.start")),
])
def test_unstorable_text_answers_alike_switched_off_unknown_and_foreign(path, feature, caps):
    """The 400 is decided before the switch and any lookup, so it tells a device nothing about either."""
    world = adapter_case("d02-alike-own", caps=caps)
    foreign = adapter_case("d02-alike-foreign", caps=caps)

    def body(binding_id):
        item = {"binding_id": binding_id, "observed_at": int(time.time()), "state": "idle"}
        if path == "status":
            return {"items": [{**item, "error_detail": "bad\x00"}]}
        if path == "events":
            return {"events": [{"operation_id": "00000000-0000-4000-8000-000000000d02", "binding_id": binding_id,
                                "type": "detection.reported", "observed_at": item["observed_at"],
                                "data": {"message": "bad\x00"}}]}
        return {"binding_id": binding_id, "credential": {"type": "nfc", "value": "bad\x00"}}

    def answer(binding_id):
        before = effects(signed=True)
        response = world["sim"].post(path, body(binding_id))
        unchanged(before, signed=True)
        return response.status_code, response.content

    unknown, other = answer(str(uuid4())), answer(foreign["binding_id"])
    space = world["space"]
    space.enabled_features = [key for key in space.enabled_features if key != feature]
    space.save(update_fields=["enabled_features"])
    switched_off = answer(world["binding_id"])

    assert switched_off == unknown == other
    assert switched_off[0] == 400


@pytest.mark.parametrize("path", ["status", "events"])
def test_signed_batch_rechecks_feature_after_taking_tenant_lock(adapter_world, monkeypatch, path):
    original_lock = adapter_access.lock_tenant
    original_enabled = adapter_access.adapters_enabled
    locks = []

    def lock(*args, **kwargs):
        result = original_lock(*args, **kwargs)
        locks.append(result.pk)
        return result

    monkeypatch.setattr(adapter_access, "lock_tenant", lock)
    monkeypatch.setattr(adapter_access, "adapters_enabled",
                        lambda *args: not locks and original_enabled(*args))
    item = {"binding_id": adapter_world["binding_id"], "observed_at": int(time.time()), "state": "idle"}
    if path == "status":
        body = {"items": [item]}
    else:
        _, body, _, _ = payload(adapter_world, "events")
    before = effects(signed=True)
    response = adapter_world["sim"].post(path, body)
    assert (response.status_code, response.data.get("code"), locks) == (
        404, "not_found", [adapter_world["space"].pk])
    unchanged(before, signed=True)


def test_later_invalid_status_prevents_liveness_and_status_effects(adapter_world, monkeypatch):
    def prohibit_activity(*args, **kwargs):
        pytest.fail("The status batch must be validated before changing device activity")

    monkeypatch.setattr(services_adapter_status, "record_activity_locked", prohibit_activity)
    now = int(time.time())
    first = {"binding_id": adapter_world["binding_id"], "observed_at": now, "state": "idle"}
    before = effects(signed=True)
    response = adapter_world["sim"].post("status", {"items": [first, {**first, "observed_at": now + 600}]})
    assert (response.status_code, response.data.get("code")) == (400, "observed_in_future")
    unchanged(before, signed=True)


def test_later_invalid_event_matches_with_reserved_or_unused_first_key(adapter_world, monkeypatch):
    _, body, _, _ = payload(adapter_world, "events")
    stored = adapter_world["sim"].post("events", body)
    assert (stored.status_code, stored.data.get("code")) == (200, None)
    first = {**body["events"][0], "binding_id": _replace_binding(adapter_world, "maintenance.report")}
    unused = {**first, "operation_id": str(uuid4())}
    invalid = {**unused, "operation_id": str(uuid4()), "data": {**unused["data"], "severity": "invalid"}}

    def prohibit_event_save(*args, **kwargs):
        pytest.fail("The event batch must be validated before the first insert")

    monkeypatch.setattr(AdapterEvent, "save", prohibit_event_save)
    before = effects(signed=True)
    reserved = adapter_world["sim"].post("events", {"events": [first]})
    assert (reserved.status_code, reserved.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)

    responses = []
    for candidate in (first, unused):
        before = effects(signed=True)
        response = adapter_world["sim"].post("events", {"events": [candidate, invalid]})
        assert (response.status_code, response.data.get("code")) == (400, "invalid_payload")
        unchanged(before, signed=True)
        responses.append(response.content)
    assert responses[0] == responses[1]


def test_event_repeated_in_one_batch_is_stored_once(adapter_world):
    key, body, _, _ = payload(adapter_world, "events")
    item = body["events"][0]
    faults = MachineErrorLog.objects.count()
    response = adapter_world["sim"].post("events", {"events": [item, item]})
    assert (response.status_code, response.data.get("code"), response.data) == (200, None, {"results": [
        {"operation_id": key, "result": "stored"}, {"operation_id": key, "result": "duplicate"},
    ]})
    assert AdapterEvent.objects.filter(device=adapter_world["device"], operation_id=key).count() == 1
    assert MachineErrorLog.objects.count() == faults + 1


def test_session_start_switch_precedes_storage_and_access_decisions(monkeypatch):
    world = adapter_case("d02-session-start-disabled", caps=("status", "session.start"))
    space = world["space"]
    space.enabled_features = [key for key in space.enabled_features if key != "machines.sessions"]
    space.save(update_fields=["enabled_features"])
    for value, refusal in (("DEADBEEF", (404, "not_found")), ("bad\x00payload", (400, "invalid_payload"))):
        before = effects(signed=True)
        response = world["sim"].post("sessions/start", {
            "binding_id": world["binding_id"], "credential": {"type": "nfc", "value": value},
        })
        assert (response.status_code, response.data.get("code")) == refusal
        unchanged(before, signed=True)

    world["space"].enabled_features.append("machines.sessions")
    world["space"].save(update_fields=["enabled_features"])
    original_lock = adapter_access.lock_tenant

    def close_sessions_at_lock(*args, **kwargs):
        space = original_lock(*args, **kwargs)
        space.enabled_features.remove("machines.sessions")
        space.save(update_fields=["enabled_features"])
        return space

    monkeypatch.setattr(adapter_access, "lock_tenant", close_sessions_at_lock)
    before = effects(signed=True)
    response = world["sim"].post("sessions/start", {
        "binding_id": world["binding_id"], "credential": {"type": "nfc", "value": "DEADBEEF"},
    })
    assert (response.status_code, response.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)


def test_detection_requires_a_binding_for_reserved_and_unused_keys(no_network):
    from apps.devices.models import AdapterBinding

    world = adapter_case("d02-detection-binding-required", caps=("status", "detection.report"))
    item = {"operation_id": str(uuid4()), "type": "detection.reported", "observed_at": int(time.time()),
            "data": {"kind": "failure", "confidence": 0.5}}
    first = world["sim"].post("events", {"events": [{**item, "binding_id": world["binding_id"]}]})
    assert (first.status_code, first.data.get("code"), first.data) == (200, None, {"results": [
        {"operation_id": item["operation_id"], "result": "stored"},
    ]})

    AdapterBinding.objects.get(pk=world["binding_id"]).delete()
    assert AdapterEvent.objects.get(operation_id=item["operation_id"]).binding_id is None
    refusals = []
    for operation_id in (item["operation_id"], str(uuid4())):
        candidate = {**item, "operation_id": operation_id}
        before = effects(signed=True)
        refused = world["sim"].post("events", {"events": [candidate]})
        assert (refused.status_code, refused.data.get("code")) == (400, "binding_required")
        unchanged(before, signed=True)
        refusals.append(refused.content)

        before = effects(signed=True)
        hidden = world["sim"].post("events", {"events": [{**candidate, "binding_id": world["binding_id"]}]})
        assert (hidden.status_code, hidden.data.get("code")) == (404, "binding_unknown")
        unchanged(before, signed=True)
    assert refusals[0] == refusals[1]


def test_deleted_event_binding_does_not_make_its_receipt_unbound(adapter_world):
    from apps.devices.models import AdapterBinding

    key = str(uuid4())
    note = {"operation_id": key, "type": "adapter.note", "observed_at": int(time.time()),
            "data": {"message": "Original note"}}
    original = {**note, "binding_id": adapter_world["binding_id"]}
    first = adapter_world["sim"].post("events", {"events": [original]})
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": key, "result": "stored"}]})
    AdapterBinding.objects.get(pk=adapter_world["binding_id"]).delete()
    assert AdapterEvent.objects.get(operation_id=key).binding_id is None
    for retry in (note, {**note, "data": {"message": "Changed note"}}):
        before = effects(signed=True)
        response = adapter_world["sim"].post("events", {"events": [retry]})
        assert (response.status_code, response.data.get("code")) == (404, "not_found")
        unchanged(before, signed=True)
    unbound = {**note, "operation_id": str(uuid4())}
    assert adapter_world["sim"].post("events", {"events": [unbound]}).data == {
        "results": [{"operation_id": unbound["operation_id"], "result": "stored"}],
    }
    replay = adapter_world["sim"].post("events", {"events": [unbound]})
    assert (replay.status_code, replay.data) == (
        200, {"results": [{"operation_id": unbound["operation_id"], "result": "duplicate"}]},
    )


def test_retired_machine_cannot_replay_or_store_fault_or_status(adapter_world):
    from apps.devices.models import AdapterStatus

    key, body, _, _ = payload(adapter_world, "events")
    first = adapter_world["sim"].post("events", body)
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": key, "result": "stored"}]})
    type(adapter_world["machine"]).objects.filter(pk=adapter_world["machine"].pk).update(is_active=False)
    before = effects(signed=True)
    original = adapter_world["sim"].post("events", body)
    unchanged(before, signed=True)
    before = effects(signed=True)
    fresh = adapter_world["sim"].post("events", {"events": [{**body["events"][0], "operation_id": str(uuid4())}]})
    assert (original.status_code, original.data.get("code"), original.content) == (
        404, "binding_unknown", fresh.content)
    assert fresh.status_code == 404
    unchanged(before, signed=True)
    item = {"binding_id": adapter_world["binding_id"], "observed_at": int(time.time()), "state": "idle"}
    device_id = adapter_world["device"].pk
    devices = Device.objects.filter(pk=device_id)
    seen_at = devices.values_list("last_seen_at", flat=True).get()
    before = effects(signed=True, device_heartbeat=device_id)
    status = adapter_world["sim"].post("status", {"items": [item]})
    assert (status.status_code, status.data.get("code"), status.data["results"]) == (
        200, None, [{"binding_id": item["binding_id"], "result": "unknown_binding"}],
    )
    assert not AdapterStatus.objects.filter(binding_id=item["binding_id"]).exists()
    refreshed_at = devices.values_list("last_seen_at", flat=True).get()
    assert seen_at is None or refreshed_at > seen_at
    assert before.observed_at <= refreshed_at
    unchanged(before, signed=True)


def test_event_receipt_precedes_data_shape_validation(adapter_world):
    key, body, _, _ = payload(adapter_world, "events")
    first = adapter_world["sim"].post("events", body)
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": key, "result": "stored"}]})
    body["events"][0]["data"] = []
    before = effects(signed=True)
    replay = adapter_world["sim"].post("events", body)
    assert (replay.status_code, replay.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)
    body["events"][0]["operation_id"] = str(uuid4())
    before = effects(signed=True)
    fresh = adapter_world["sim"].post("events", body)
    assert (fresh.status_code, fresh.data.get("code")) == (400, "invalid_payload")
    unchanged(before, signed=True)


def test_event_receipt_distinguishes_json_boolean_from_number(adapter_world):
    key = str(uuid4())
    item = {"operation_id": key, "binding_id": adapter_world["binding_id"], "type": "safety.area_cleared",
            "observed_at": int(time.time()), "data": {"confirmed": True}}
    first = adapter_world["sim"].post("events", {"events": [item]})
    assert (first.status_code, first.data) == (200, {"results": [{"operation_id": key, "result": "stored"}]})
    before = effects(signed=True)
    item["data"]["confirmed"] = 1
    replay = adapter_world["sim"].post("events", {"events": [item]})
    assert (replay.status_code, replay.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)
