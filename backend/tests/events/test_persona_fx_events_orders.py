"""Persona-events F7 / r2 F3 (decision 2144): a seat hold only with a live events rail. Needs PostgreSQL.

Nothing here patches `_has_live_rail`: the real `online_payments_enabled(space, "events")` decides. Without a
payment source the order stays pending as money owed at the space, takes no hold, and the expiry sweep leaves it
alone; with the rail (payments module, switches, a test provider) the hold is taken for 30 minutes.
"""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import reminders_payments
from apps.events.models import EventCheckoutHold, EventOrder
from apps.payments.availability import online_payments_enabled
from tests.events.orders_helpers import place, ticketed_event, verified

pytestmark = pytest.mark.django_db


def test_no_payment_source_means_no_hold_and_the_sweep_leaves_the_order_pending(monkeypatch):
    space, event, _staff, ticket = ticketed_event(amount=10, capacity=3)
    assert "events.seat_holds" in space.enabled_features and not online_payments_enabled(space, "events")
    assert place(verified("buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = EventOrder.objects.get()
    assert order.status == "pending"
    assert not EventCheckoutHold.objects.filter(order=order).exists()
    later = timezone.now() + timedelta(minutes=31)
    monkeypatch.setattr(timezone, "now", lambda: later)
    assert reminders_payments.due_expiries(50) == []
    reminders_payments._expire_locked(order.pk, None, None)
    order.refresh_from_db()
    assert order.status == "pending"


def test_with_a_live_rail_the_hold_lasts_thirty_minutes(events_rail):
    space, event, _staff, ticket = ticketed_event(amount=10, capacity=3)
    assert online_payments_enabled(space, "events")
    before = timezone.now()
    assert place(verified("buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    hold = EventCheckoutHold.objects.get(order=EventOrder.objects.get())
    assert before + timedelta(minutes=30) <= hold.expires_at <= timezone.now() + timedelta(minutes=30)
