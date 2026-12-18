"""EVT-GAP-C2: event equipment return window (desk PATCH) and bulk plan (plan POST) by event state (decision 1172).

Both go through `equipment_window.planning_event`, which answers a CANCELLED or COMPLETED event with 404 `not_found` before the
body is read, so a closed event takes neither command and writes nothing. A published event applies them with the exact row,
audit and request effect (live proofs: `test_event_equipment_221b.py`). Nothing is reserved by a plan; only requests are created.
"""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.events.models_loan_context import EventLoanContext
from apps.hardware_requests.models import HardwareRequest
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.test_event_equipment_desk import _enable, _event, _register
from tests.events.test_event_workshop_machines import client_for
from tests.return_helpers import make_product
from tests.test_request_workflow import make_user

pytestmark = pytest.mark.django_db(transaction=True)
CLOSED = [Event.Status.CANCELLED, Event.Status.COMPLETED]


def _world(slug, status):
    maker = l6_space(slug)
    _enable(maker)
    return maker, make_staff(maker), _event(maker, status=status)


@pytest.mark.parametrize("status", [Event.Status.PUBLISHED, *CLOSED])
def test_desk_return_window_applies_on_a_published_event_and_is_not_found_on_a_closed_one(status):
    maker, staff, event = _world(f"evtc2-desk-{status}", status)
    url = reverse("event-equipment-desk", kwargs={"makerspace_id": maker.pk, "event_id": event.pk})
    response = client_for(staff).patch(url, {"equipment_return_hours": 24}, format="json")
    event.refresh_from_db()
    changed = AuditLog.objects.filter(action="event.equipment_return_window_changed", makerspace=maker)
    if status == Event.Status.PUBLISHED:
        assert (response.status_code, response.data["equipment_return_hours"]) == (200, 24)
        assert (event.equipment_return_hours, changed.count()) == (24, 1)
    else:
        assert (response.status_code, response.data["code"]) == (404, "not_found"), response.data
        assert (event.equipment_return_hours, changed.count()) == (None, 0)


@pytest.mark.parametrize("status", [Event.Status.PUBLISHED, *CLOSED])
def test_bulk_plan_creates_requests_on_a_published_event_and_is_not_found_on_a_closed_one(status):
    maker, staff, event = _world(f"evtc2-plan-{status}", status)
    product = make_product(maker, name="Soldering iron", total_quantity=10, available_quantity=10)
    person = make_user(f"evtc2-plan-{status}-{uuid4().hex[:5]}")
    registration = _register(event, person)
    url = reverse("event-equipment-plan", kwargs={"makerspace_id": maker.pk, "event_id": event.pk})
    body = {"operation_id": str(uuid4()), "requested_for": "Soldering lab",
            "lines": [{"product_id": product.pk, "quantity": 1}],
            "participants": [{"registration_id": registration.pk}]}
    response = client_for(staff).post(url, body, format="json")
    rows = HardwareRequest.objects.filter(makerspace=maker)
    if status == Event.Status.PUBLISHED:
        assert response.status_code == 200, response.data
        assert [row["outcome"] for row in response.data["results"]] == ["created"]
        assert [(row.requester_id) for row in rows] == [person.pk]
        assert EventLoanContext.objects.filter(event=event, active=True).count() == 1
    else:
        assert (response.status_code, response.data["code"]) == (404, "not_found"), response.data
        assert not rows.exists()
        assert not EventLoanContext.objects.filter(event=event).exists()
    product.refresh_from_db()
    assert product.available_quantity == 10
