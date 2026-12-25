"""Decision 2265, round 2, without a database: who the retry acts as, and what it writes when it cannot act."""
from datetime import timedelta
from inspect import unwrap
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.events import orders_attendees, orders_money_back, orders_seating


def _seat_world(monkeypatch, *, seat_status="unclaimed", event_status="published", ends_in=1):
    event = NS(status=event_status, ends_at=timezone.now() + timedelta(hours=ends_in))
    calls = []
    rows = NS(values_list=lambda *names: NS(first=lambda: (3, 4, seat_status)[:len(names)]))
    monkeypatch.setattr(orders_seating.EventOrderSeat, "objects", NS(filter=lambda **k: rows))
    monkeypatch.setattr(orders_seating.Event, "objects", NS(get=lambda pk: event))
    monkeypatch.setattr("apps.accounts.models.User.objects", NS(get=lambda pk: "buyer"))
    for name in ("_retry", "_keep_reason", "_confirm_waiting"):
        monkeypatch.setattr(orders_seating, name, lambda event, _name=name, **k: calls.append((_name, k)) or False)
    return calls


def test_a_running_event_is_tried_as_the_buyer(monkeypatch):
    calls = _seat_world(monkeypatch)
    orders_seating.retry_seat(9)
    assert calls == [("_retry", {"member": "buyer", "actor": "buyer", "seat_id": 9})]


@pytest.mark.parametrize("world", [{"event_status": "completed"}, {"ends_in": -1}])
def test_an_event_that_is_over_gets_a_reason_and_no_registration(monkeypatch, world):
    calls = _seat_world(monkeypatch, **world)
    orders_seating.retry_seat(9)
    assert calls == [("_keep_reason", {"actor": None, "seat_id": 9, "problem": "closed"})]


def test_a_claimed_place_that_waits_is_confirmed_by_the_system(monkeypatch):
    calls = _seat_world(monkeypatch, seat_status="claimed")
    orders_seating.retry_seat(9)
    assert calls == [("_confirm_waiting", {"actor": None, "seat_id": 9})]


@pytest.mark.parametrize("exc, problem", [(PermissionDenied(), "not_allowed"), (RuntimeError("no key"), "try_again")])
def test_a_refusal_before_the_place_is_reached_is_kept_by_the_system(monkeypatch, exc, problem):
    calls = _seat_world(monkeypatch)
    monkeypatch.setattr(orders_seating, "_retry", lambda *a, **k: (_ for _ in ()).throw(exc))
    orders_seating.retry_seat(9)
    assert calls == [("_keep_reason", {"actor": None, "seat_id": 9, "problem": problem})]


@pytest.mark.parametrize("buyers, back, kept", [(True, False, "closed"), (True, True, "refunded"), (False, False, "")])
def test_only_the_buyers_own_place_gets_the_reason(monkeypatch, buyers, back, kept):
    marked = []
    monkeypatch.setattr(orders_seating, "_open_seat", lambda event, seat_id: NS(order=NS(), seating_problem=""))
    monkeypatch.setattr(orders_seating, "mark", lambda seat, problem, **k: marked.append(problem))
    monkeypatch.setattr(orders_attendees, "is_buyer_seat", lambda seat: buyers)
    monkeypatch.setattr(orders_money_back, "money_back", lambda seat, partly=False: back)
    unwrap(orders_seating._keep_reason)(None, actor=None, seat_id=1, problem="closed")
    assert marked == [kept]


@pytest.mark.parametrize("status, cases, waiting", [
    ("void", ["open"], True), ("void", ["approval_failed"], True), ("void", ["approved"], False),
    ("void", ["declined"], False), ("void", [], False), ("void", [None], False), ("void", ["approved", "open"], True),
    ("unclaimed", ["open"], False),
])
def test_the_buyer_reads_to_review_only_while_a_refund_waits(status, cases, waiting):
    """A refund that was already paid must not still say that somebody will look at it (r3, screens-05-r3 F6)."""
    from apps.events.serializers_ticketing_orders import OrderSeatSerializer
    dues = [NS(refund_case=case and NS(status=case)) for case in cases]
    seat = NS(status=status, dues=NS(select_related=lambda *_names: dues))
    assert OrderSeatSerializer().get_refund_waiting(seat) is waiting
