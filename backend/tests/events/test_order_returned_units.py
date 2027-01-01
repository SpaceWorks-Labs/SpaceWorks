"""Decision 2265, round 3, without a database: every refund of an order finds the place it belongs to."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import orders_refund_places
from apps.events.orders_returned import Returned, tally
from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed


def _refund(pk, amount, status="succeeded", amends=None, key=""):
    return NS(pk=pk, amount=D(amount), status=status, amends_id=amends, capture_payment_key=key)


def _case(pk, *dues, status="approved", refund=None, due=0, shares=()):
    rows = [NS(seat_id=seat, amount=D(amount), kind=kind) for seat, amount, kind in dues]
    return NS(pk=pk, status=status, refund_id=refund, due_amount=D(due), policy_snapshot={"shares": list(shares)},
              event_order_dues=NS(all=lambda: rows))


def _count(refunds, cases=(), names=None, registrations=None, **options):
    return tally(refunds, list(cases), names or {}, registrations or {}, **options)


def test_a_cancelled_registration_names_its_place():
    back = _count([_refund(1, 9)], [_case(5, (11, 10, "seat_cancelled"), refund=1)])
    assert (back.of(11), back.unknown, back.by_hand(11)) == (D(9), 0, 0)


def test_a_refund_by_hand_counts_where_staff_said():
    back = _count([_refund(1, 12)], names={1: [(11, D(10)), (None, D(2))]})
    assert (back.of(11), back.by_hand(11), back.no_place, back.unknown) == (D(10), D(10), D(2), 0)


def test_a_corrected_receipt_keeps_the_place():
    back = _count([_refund(1, 10), _refund(2, 10, amends=1)], names={1: [(11, D(10))]})
    assert (back.of(11), back.unknown) == (D(10), 0)


def test_a_price_drop_and_a_cheaper_ticket_lower_the_price_of_their_place():
    drop = {"source": "price_drop", "item": "registration:77", "share": "3"}
    back = _count([_refund(1, 3)], [_case(5, refund=1, shares=[drop]),
                                    _case(6, (12, 4, "type_change"), status="open", due=4)], registrations={77: 11})
    assert (back.of(11), back.lowered(11), back.of(12), back.lowered(12)) == (D(3), D(3), D(4), D(4))


def test_a_refund_the_provider_took_back_waits_for_the_same_place():
    refunds = [_refund(1, 10), _refund(2, 10, status="failed", amends=1)]
    alone = _case(9, status="approval_failed", refund=2, due=10)
    assert _count(refunds, [alone], {1: [(11, D(10))]}).of(11) == D(10)
    first = _case(5, (11, 10, "unfulfilled"), refund=1)
    joined = _case(6, (12, 4, "seat_cancelled"), status="approval_failed", refund=2, due=14,
                   shares=[{"rule": "provider_refund_failed", "share": "10", "refund_id": 1}])
    back = _count(refunds, [first, joined])
    assert (back.of(11), back.of(12), back.unknown) == (D(10), D(4), 0)


def test_only_money_of_this_charge_that_still_counts_is_counted():
    refunds = [_refund(1, 10, status="failed"), _refund(2, 5, key="other-capture"), _refund(3, 4)]
    back = _count(refunds, [_case(5, (11, 10, "seat_cancelled"), status="declined", due=10)])
    assert (back.of(11), back.unknown) == (0, D(4))


def test_an_approval_cut_below_what_was_due_says_what_each_place_got():
    drops = [{"source": "price_drop", "item": f"registration:{pk}", "share": "20"} for pk in (77, 78)]
    case = _case(5, refund=1, due=40, shares=drops)
    case.approved_amount = D(20)
    back = _count([_refund(1, 20, status="pending")], [case], registrations={77: 11, 78: 12})
    assert back.approved == {5: {11: D(20), 12: 0}}
    assert (back.on_way.get(11), back.on_way.get(12)) == (D(20), None)


def test_the_case_being_decided_does_not_count_against_itself():
    waiting = _case(5, (11, 10, "seat_cancelled"), status="open", due=10)
    assert _count([], [waiting]).of(11) == D(10)
    assert _count([], [waiting], without=5).of(11) == 0


@pytest.fixture
def order(monkeypatch):
    """Two paid places of 10 and a fee of 1; nothing went back yet."""
    seats = [NS(pk=pk, status="claimed", attendee_email=mail, line=NS(label="General"))
             for pk, mail in ((11, "ana@example.test"), (12, ""))]
    row = NS(status="paid", event_id=1, event=NS(status="published"), seats=NS(
        select_related=lambda *a: NS(order_by=lambda *a: seats), count=lambda: len(seats)),
        lines=NS(filter=lambda **k: NS(exists=lambda: state.addon)))
    for seat in seats:
        seat.order = row
    state = NS(back=Returned(), named=D(0), balance=D(21), addon=False, seats=seats, row=row)
    monkeypatch.setattr(orders_refund_places.EventOrder, "objects", NS(select_related=lambda *a: NS(
        filter=lambda **k: NS(first=lambda: row))))
    monkeypatch.setattr("apps.events.orders_returned.returned", lambda order, payment, without=None: state.back)
    monkeypatch.setattr("apps.events.orders_settlement.place_share", lambda seat, payment: D(10))
    monkeypatch.setattr("apps.payments.refund_policy.unrefunded_balance", lambda payment, **_more: state.balance)
    monkeypatch.setattr("apps.payments.refund_policy.refundable_balance", lambda payment, **_more: state.balance)
    monkeypatch.setattr("apps.payments.services_refund_cases._active", lambda payment: None)
    monkeypatch.setattr(orders_refund_places, "_named_by_case", lambda order, payment, case: state.named)
    return state


PAYMENT = NS(subject_type="event_order", subject_id=1, makerspace_id=1)
CASE = NS(pk=5, separate_capture=False, event_order_dues=NS(all=lambda: []))


def _places(amount, **options):
    return orders_refund_places.places_for(PAYMENT, D(amount), **options)


def test_a_part_refund_of_several_places_asks_which_one(order):
    with pytest.raises(RefundCaseConflict) as asked:
        _places(10)
    assert asked.value.detail["code"] == "refund_place_required"
    assert asked.value.detail["places"] == [
        {"seat_id": 11, "number": 1, "ticket": "General", "status": "claimed", "attendee": "a***@example.test",
         "price": "10", "returned": "0", "waiting": "0"},
        {"seat_id": 12, "number": 2, "ticket": "General", "status": "claimed", "attendee": "", "price": "10",
         "returned": "0", "waiting": "0"}]
    with pytest.raises(RefundCaseConflict):
        _places(10, case=CASE)  # somebody asked for a refund without saying for whom


def test_staff_name_the_place_or_none(order):
    assert _places(10, seat_ids=[12]) == [(12, D(10))]
    assert _places(12, seat_ids=[12]) == [(12, D(10)), (None, D(2))]
    assert _places(15, seat_ids=[12, 11]) == [(11, D(10)), (12, D(5))]
    assert _places(3, seat_ids=[]) == [(None, D(3))]
    with pytest.raises(RefundNotAllowed) as refused:
        _places(10, seat_ids=[99])
    assert refused.value.detail["code"] == "refund_place_invalid"


def test_nobody_is_asked_what_is_already_known(order):
    assert _places(21) == [(11, D(10)), (12, D(10)), (None, D(1))]
    assert _places(8, case=CASE, cancel_tickets=True) == [(11, D(8))]
    order.named = D(10)
    assert _places(10, case=CASE) == []
    order.named, order.row.event = D(0), NS(status="cancelled")
    assert _places(10) == []
    order.row.event = NS(status="published")
    del order.seats[1]
    assert _places(4) == [(11, D(4))]
    order.addon = True
    with pytest.raises(RefundCaseConflict):
        _places(4)  # the money may be for the add-on


def test_a_charge_without_places_is_left_alone():
    other = NS(subject_type="booking", subject_id=1, makerspace_id=1)
    assert orders_refund_places.places_for(other, D(5)) == []
