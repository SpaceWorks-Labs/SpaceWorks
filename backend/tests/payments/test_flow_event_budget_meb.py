"""MONEY-EVT-B (decision 1226): the event finance budget PUT by object state, over real HTTP.

Live = a published event: the budget is appended (exact body, one audit row) and the newest revision is the budget.
Closed = a cancelled event: the budget stays settable (it is bookkeeping, not a sale), still audited, still scoped to the
event's own space. A bad body and an unknown event are refused with nothing stored.
"""
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.payments.models_event_budget import EventFinanceBudget
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_event
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.modules.switch_matrix_object_helpers import client_for

pytestmark = pytest.mark.django_db(transaction=True)
ORIGIN = {"HTTP_ORIGIN": "http://localhost:5000"}


def _put(client, space, event_id, body):
    url = reverse("finance-event-budget", kwargs={"makerspace_id": space.pk, "event_id": event_id})
    return client.put(url, body, format="json", **ORIGIN)


def _audits(space):
    return AuditLog.objects.filter(makerspace=space, action="ledger.event_budget_set").count()


def test_a_budget_is_appended_for_a_published_event_and_for_a_cancelled_one_and_refuses_the_rest_exactly():
    space = live_space("meb-budget", MODULE_KEYS)
    manager = make_staff(space, username="meb-budget-mgr", access_status="active")
    client = client_for(manager, space, False)
    live, cancelled = make_event(space), make_event(space, title="Called off", status=Event.Status.CANCELLED)

    first = _put(client, space, live.pk, {"currency": "inr", "amount": "1500.000"})
    assert first.status_code == 200 and (first.data["currency"], Decimal(first.data["amount"])) == ("inr", Decimal("1500"))
    second = _put(client, space, live.pk, {"currency": "inr", "amount": "1800.000"})
    assert second.status_code == 200
    rows = list(EventFinanceBudget.objects.filter(event=live).order_by("pk"))
    assert [(r.currency, r.amount, r.set_by_id) for r in rows] == [
        ("inr", Decimal("1500"), manager.pk), ("inr", Decimal("1800"), manager.pk)]  # appended, never rewritten
    assert _audits(space) == 2

    closed = _put(client, space, cancelled.pk, {"currency": "inr", "amount": "200.000"})
    assert closed.status_code == 200 and EventFinanceBudget.objects.filter(event=cancelled).count() == 1
    assert _audits(space) == 3

    for body in ({"currency": "INR", "amount": "10"}, {"currency": "inr", "amount": "-1"}, {"currency": "inr"}):
        refused = _put(client, space, live.pk, body)
        assert refused.status_code == 400 and set(refused.data) <= {"currency", "amount"}, body
    absent = _put(client, space, 999999, {"currency": "inr", "amount": "10"})
    assert (absent.status_code, absent.data["code"]) == (404, "not_found")
    assert EventFinanceBudget.objects.count() == 3 and _audits(space) == 3
