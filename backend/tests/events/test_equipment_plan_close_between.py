"""A space closed while an equipment plan runs takes nothing for the people still waiting (pg-proof batch 14).

The plan commits one person at a time. The closing here is a real one: another connection commits it between
two people. The admission census changes the state on the request's own connection instead, so a per-person
savepoint can roll its closing back; it cannot show this."""
from threading import Thread
from uuid import uuid4

import pytest
from django.db import connection, transaction
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models_loan_context import EventLoanContext
from apps.hardware_requests import contextual_equipment_service
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.models import GuestPass
from tests.events.orders_helpers import l6_space, make_staff
from tests.events.test_event_equipment_desk import _enable, _event, _register
from tests.events.test_event_workshop_machines import client_for
from tests.return_helpers import make_product
from tests.test_request_workflow import make_user
from tests.write_admission_census.race import STATES, change_state

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_tenancy]


def _written(maker):
    return {
        "requests": HardwareRequest.objects.filter(makerspace=maker).count(),
        "loan contexts": EventLoanContext.objects.filter(makerspace=maker).count(),
        "guest passes": GuestPass.objects.filter(makerspace=maker).count(),
        "audit rows": AuditLog.objects.filter(makerspace=maker).count(),
    }


def _on_another_connection(work):
    failures = []

    def run():
        try:
            work()
        except BaseException as exc:  # a thread swallows it otherwise
            failures.append(exc)
        finally:
            connection.close()

    thread = Thread(target=run)
    thread.start()
    thread.join(timeout=60)
    assert not thread.is_alive() and not failures, failures


@pytest.mark.parametrize("state,code", [state for state in STATES if state[1]])
def test_a_space_closed_between_two_people_takes_nothing_for_the_second(state, code, monkeypatch):
    maker = l6_space(f"plan-close-{state.replace('_', '-')}")
    _enable(maker, "public_inventory", "membership")
    maker.enabled_features = sorted(set(maker.enabled_features) | {"membership.guest_passes", "events.guest_passes"})
    maker.public_site_enabled = maker.public_inventory_enabled = True
    maker.save(update_fields=["enabled_features", "public_site_enabled", "public_inventory_enabled"])
    staff, event = make_staff(maker), _event(maker)
    product = make_product(maker, name="Soldering iron", total_quantity=10, available_quantity=10)
    regs = [_register(event, make_user(f"plan-close-{i}-{uuid4().hex[:5]}")) for i in range(2)]
    create, at_close = contextual_equipment_service.create_pending, []

    def close():
        change_state(maker.pk, state)
        at_close.append(_written(maker))

    def create_then_close(**kwargs):
        result = create(**kwargs)
        if not at_close:  # runs once the first person's transaction has committed
            transaction.on_commit(lambda: _on_another_connection(close))
        return result

    monkeypatch.setattr(contextual_equipment_service, "create_pending", create_then_close)
    url = reverse("event-equipment-plan", kwargs={"makerspace_id": maker.pk, "event_id": event.pk})
    response = client_for(staff).post(url, {
        "operation_id": str(uuid4()), "requested_for": "Soldering lab",
        "lines": [{"product_id": product.pk, "quantity": 1}],
        "participants": [{"registration_id": reg.pk} for reg in regs]}, format="json")

    # The first person's request stays; the refusal answers for the rest and writes nothing, no summary row either.
    assert at_close and at_close[0]["requests"] == at_close[0]["loan contexts"] == 1, (at_close, response.content)
    assert _written(maker) == at_close[0], response.content
    assert (response.status_code, response.json()["code"]) == (423, code), response.content
