"""Decision 2265, round 3: a place is given back on one connection while the sweep fills it on another."""
from datetime import timedelta
from threading import Event as Flag

import pytest
from django.db import close_old_connections, connections
from django.urls import reverse
from django.utils import timezone

from apps.events import orders_claims, orders_settlement
from apps.events.models import EventOrder, EventOrderSeat, EventRegistration
from apps.events.orders_seating import retry_seat
from apps.payments.models import RefundCase
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def empty_place(monkeypatch):
    buyer = verified("race-buyer")
    _space, event, staff, ticket = ticketed_event(amount=10)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = EventOrder.objects.get()
    with monkeypatch.context() as patch:
        patch.setattr(orders_claims, "fill_seat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
        settle_offline(order_payment(order), staff)
    order.seats.update(seating_checked_at=timezone.now() - timedelta(hours=1))
    return staff, order, order.seats.get()


def _pausing(real, reached, go_on):
    def run(*args, **kwargs):
        reached.set()
        assert go_on.wait(timeout=10)
        return real(*args, **kwargs)
    return run


def _on_its_own_connection(work):
    close_old_connections()
    try:
        return work()
    finally:
        connections.close_all()


@pytest.mark.parametrize("first", ["sweep", "give back"])
def test_a_place_is_filled_or_given_back_never_both(first, empty_place, monkeypatch):
    staff, order, seat = empty_place
    reached, go_on = Flag(), Flag()
    owner, name = (orders_claims, "fill_seat") if first == "sweep" else (orders_settlement, "_void_duplicate_seat")
    monkeypatch.setattr(owner, name, _pausing(getattr(owner, name), reached, go_on))
    jobs = {
        "sweep": lambda: retry_seat(seat.pk),
        "give back": lambda: client_for(staff).post(reverse("admin-event-order-seat-give-back", kwargs={
            "pk": order.pk, "seat_id": seat.pk}), {}, format="json").status_code,
    }
    second = next(name for name in jobs if name != first)
    with ThreadPoolExecutor(max_workers=2) as pool:
        leading = pool.submit(_on_its_own_connection, jobs[first])
        try:
            assert reached.wait(timeout=10)
            following = pool.submit(_on_its_own_connection, jobs[second])
        finally:
            go_on.set()
        answers = {first: leading.result(timeout=20), second: following.result(timeout=20)}
    state = EventOrderSeat.objects.get().status, EventRegistration.objects.count(), RefundCase.objects.count()
    if first == "sweep":
        assert (answers["sweep"], state) == (True, ("claimed", 1, 0))
        assert answers["give back"] == 409
    else:
        assert (answers["give back"], state) == (200, ("void", 0, 1))
        assert not answers["sweep"]
