"""B03 r2 F7: buyer cancel, event cancel and the pay-window sweep call the provider with no transaction open."""
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.events import orders_cancel, services
from apps.events.models import EventCheckoutHold, EventOrder
from apps.events.reminders_payments import sweep_order_checkouts_task
from apps.payments import reconciliation

from .test_checkout_holds import place, ticketed_event, verified

# The sweep finds an order by its seat hold, which only a live rail creates (decision 2144).
pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("events_rail")]


@pytest.mark.parametrize("path", ["buyer", "event", "sweep"])
def test_no_provider_call_holds_a_lock(monkeypatch, path):
    space, event, staff, ticket = ticketed_event(amount=10, capacity=1)
    buyer = verified("buyer")
    place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    order = EventOrder.objects.get()
    seen = []
    close = lambda payment, **_: seen.append(connection.in_atomic_block) or True  # noqa: E731
    monkeypatch.setattr(reconciliation, "_expire_checkout_best_effort", close)
    from apps.payments import reconciliation_rail
    monkeypatch.setattr(reconciliation_rail, "_expire_checkout_best_effort", close)
    if path == "buyer":
        orders_cancel.cancel_pending_order(order, actor=buyer)
    elif path == "event":
        services.cancel(event, actor=staff)
    else:
        EventCheckoutHold.objects.filter(order=order).update(expires_at=timezone.now() - timedelta(seconds=1))
        sweep_order_checkouts_task()
    assert seen and set(seen) == {False}
