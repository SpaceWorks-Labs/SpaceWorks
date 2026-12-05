"""Real signed HTTP retries: fresh nonce, same operation UUID, one domain effect."""
from copy import deepcopy
import time
from uuid import uuid4

import pytest

from apps.audit.models import AuditLog
from apps.devices.models import AdapterEvent, AdapterUsageLog, DeviceRequestNonce
from apps.machines.models import MachineErrorLog
from tests.census.defects_census_D02 import ReplayMismatch, replay_assertion
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network, seed_context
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
    expected["result"] = "duplicate"
    assert second.status_code == 200, second.data
    assert second.data == ({"results": [expected]} if operation == "events" else expected)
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
