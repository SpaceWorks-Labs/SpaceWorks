"""Round 7: bulk event equipment plan replayed by operation_id.

events/equipment_window.plan_for_participants derives one contextual-request key
per participant (uuid5(operation_id, "registration:<id>"), line ~169); a pure
replay answers ``replayed`` per row with the same request and writes no second
audit ("m11", line ~181). A changed plan under the same key reaches each row's
contextual receipt, which refuses the different intent as a per-row typed error.
World built by the 221b equipment suite (tests/events/test_event_equipment_221b.py).
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_lending]
CASES = {"apps.events.views_equipment_window.EventEquipmentPlanView:POST": ("same", "changed")}


def _planned():
    from tests.events.orders_helpers import l6_space, make_staff
    from tests.events.test_event_equipment_desk import _enable, _event, _register
    from tests.events.test_event_workshop_machines import client_for
    from tests.return_helpers import make_product
    from tests.test_request_workflow import make_user
    maker = l6_space("d02-plan-" + uuid4().hex[:6])
    _enable(maker, "public_inventory")
    maker.public_site_enabled = maker.public_inventory_enabled = True
    maker.save(update_fields=["public_site_enabled", "public_inventory_enabled"])
    staff, event = make_staff(maker), _event(maker)
    product = make_product(maker, name="Soldering iron", total_quantity=10, available_quantity=10)
    regs = [_register(event, make_user(f"d02-plan-p{i}-{uuid4().hex[:5]}")) for i in range(2)]
    url = reverse("event-equipment-plan", kwargs={"makerspace_id": maker.pk, "event_id": event.pk})
    body = {"operation_id": str(uuid4()), "requested_for": "Soldering lab",
            "lines": [{"product_id": product.pk, "quantity": 1}],
            "participants": [{"registration_id": reg.pk} for reg in regs]}
    client = client_for(staff)
    first = client.post(url, body, format="json")
    assert first.status_code == 200, first.data
    assert [row["outcome"] for row in first.data["results"]] == ["created", "created"]
    assert HardwareRequest.objects.filter(makerspace=maker).count() == 2
    assert AuditLog.objects.filter(action="event.equipment_planned", target_id=str(event.pk)).count() == 1
    return client, url, body, first


def test_equipment_plan_retry_replays_each_participant_request():
    client, url, body, first = _planned()
    before = effects()
    replay = client.post(url, body, format="json")
    assert replay.status_code == 200, replay.data
    assert replay.data["results"] == [{**row, "outcome": "replayed"} for row in first.data["results"]]
    assert replay.data["totals"] == first.data["totals"]
    unchanged(before)


def test_equipment_plan_changed_under_the_same_key_refuses_each_row():
    client, url, body, first = _planned()
    before = effects()
    changed = client.post(url, {**body, "requested_for": "Changed purpose"}, format="json")
    assert changed.status_code == 200, changed.data
    assert [(row["outcome"], row.get("code")) for row in changed.data["results"]] == [
        ("error", "operation_conflict")] * 2
    unchanged(before)
