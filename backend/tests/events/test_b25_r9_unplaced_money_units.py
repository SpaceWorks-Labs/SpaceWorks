"""backend-B25-r9 O2 and O5: one answer for one place when refunds have no place or a case waits. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import (
    orders_give_back, orders_money_back, orders_refund_places, orders_refund_state, orders_refunds, orders_returned,
    orders_settlement, place_money,
)
from apps.payments import refund_policy, services_refund_cases
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.price_drop import find_tickets, seat_charges
from tests.events.test_returned_money_table_units import World


class SeatRows(list):
    def order_by(self, *_):
        return self


def _ledger(monkeypatch, world):
    """The real count of a place over the World's rows."""
    rows = world.seats
    order = NS(pk=1, kind="tickets", status="paid", event_id=1, event=NS(status="published"), makerspace_id=1,
               seats=NS(select_related=lambda *_: SeatRows(rows), count=lambda: len(rows)),
               lines=NS(filter=lambda **_: NS(exists=lambda: False)))
    for seat in rows:
        seat.order, seat.registration, seat.line, seat.attendee_email = order, None, NS(label="T"), ""
    payment = world.payment
    payment.__dict__.update(pk=1, member_id=5, status="paid_online", subject_type=Payment.SubjectType.EVENT_ORDER,
                            subject_id=1, makerspace_id=1, capture_flags=NS(all=lambda: []),
                            disputes=NS(all=lambda: world.disputes), refund_cases=NS(all=lambda: world.cases))
    world.disputes = []
    counted = lambda *_a, **_k: sum((row.amount for row in world.refunds), D(0))
    monkeypatch.setattr(Refund, "counted_total", classmethod(counted))
    monkeypatch.setattr("apps.payments.price_drop.open_items.hand_refunds", lambda *_a, **_k: D(0))
    monkeypatch.setattr(orders_settlement, "order_payment", lambda *_a, **_k: payment)

    def back(_order, _payment, without=None):
        return orders_returned.tally(world.refunds, world.cases, world.names, {}, without=without)
    monkeypatch.setattr(orders_returned, "returned", back)
    monkeypatch.setattr(orders_money_back, "returned", back)
    waiting = lambda: [case for case in world.cases if case.status == "open"]
    monkeypatch.setattr(RefundCase, "objects", NS(filter=lambda **_: NS(aggregate=lambda **_k: {
        "total": sum((case.due_amount for case in waiting()), D(0))})))
    monkeypatch.setattr(services_refund_cases, "_active", lambda _payment: next(iter(waiting()), None))
    monkeypatch.setattr(orders_refund_places, "EventOrder", NS(Status=orders_refund_places.EventOrder.Status, objects=NS(
        select_related=lambda *_: NS(filter=lambda **_: NS(first=lambda: order)))))
    return payment


def _unnamed(world, amount):
    world.refunds.append(NS(pk=len(world.refunds) + 1, amends_id=None, status="succeeded", capture_payment_key="",
                            amount=D(amount)))


def _lost(world, amount):
    world.disputes.append(NS(status="lost", amount=D(amount), currency="inr"))


@pytest.mark.parametrize("take", [_unnamed, _lost])
@pytest.mark.parametrize(("places", "amount", "owed"), [(2, 100, 0), (2, 50, 50), (3, 100, 0), (3, 40, 60), (2, 0, 100)])
def test_staff_and_the_holder_get_one_answer(monkeypatch, take, places, amount, owed):
    world = World(monkeypatch, "0", places)
    payment = _ledger(monkeypatch, world)
    if amount:
        take(world, amount)

    charge, = place_money.place_money(seat=world.seats[0])
    holder = [given for _charge, given in orders_give_back.cancellation_shares([charge], D(100), D(1))]

    assert orders_money_back.owed_for(world.seats[0], payment) == owed
    assert holder == ([D(owed)] if owed else [])
    # What a price drop may owe besides goes to an open item, which staff check, not to a case.
    assert (charge.offerable, charge.unsure, charge.unknown) == (owed, 100 - owed, amount)


@pytest.mark.parametrize("take", [_unnamed, _lost])
def test_all_places_together_get_what_is_left(monkeypatch, take):
    world = World(monkeypatch, "0", 3)
    payment = _ledger(monkeypatch, world)
    take(world, 40)
    given = D(0)
    for seat in world.seats:
        due = orders_money_back.owed_for(seat, payment)
        seat.status = "void"
        world._open(seat.pk, due)
        given += due

    assert given == 260


def test_the_case_says_how_much_has_no_place(monkeypatch):
    world = World(monkeypatch, "0", 2)
    _ledger(monkeypatch, world)
    _unnamed(world, 50)
    charge, = place_money.place_money(seat=world.seats[0])
    opened = []
    monkeypatch.setattr("apps.events.orders_refunds.open_order_due", lambda *_a, **kw: opened.append(kw))
    seat = NS(pk=1, order=world.seats[0].order, order_id=1)

    orders_give_back._open(charge, NS(pk=9), D(50), seat=seat, kind="seat_cancelled",
                           reason_code="registration_cancelled", actor=None)

    assert opened[0]["snapshot"]["unplaced"] == "50"


def test_a_cheaper_ticket_leaves_the_unsure_part_as_an_open_item(monkeypatch):
    """100 paid, 80 of the order's money went back without a place: 20 is sure, the other 30 staff check."""
    charge = place_money.ChargeMoney(payment=NS(currency="usd"), payer_id=1, paid=D(100), price=D(100),
                                     unknown=D(80), taken=D(80))
    cases, items = [], []
    monkeypatch.setattr(orders_give_back, "place_money", lambda _row, **_more: [charge])
    monkeypatch.setattr(orders_give_back, "_open", lambda _charge, _row, amount, **_: cases.append(amount) or amount)
    monkeypatch.setattr("apps.payments.price_drop.open_items.record", lambda *args: items.append(args[-1]))

    orders_give_back.cheaper_ticket(NS(pk=9, event=NS(makerspace=None)), D(50), actor=None)

    assert (cases, items) == ([20], [30])


@pytest.mark.parametrize("places", [1, 2])
def test_a_refund_of_everything_beside_a_waiting_case_pays_the_place(monkeypatch, places):
    world = World(monkeypatch, "0", places)
    payment = _ledger(monkeypatch, world)
    world._step("back", 1)

    parts = orders_refund_places.places_for(payment, D(100 * places))
    _unnamed(world, 100 * places)
    world.names[1] = [(seat_id, amount, False) for seat_id, amount in parts]
    world.cases[0].status = "void"  # nothing is left, so the ledger closes it

    assert parts == [(pk, D(100)) for pk in range(1, places + 1)]
    assert orders_refund_state.place_state(1, world.returned(), set(), alone=places == 1) == {"state": "paid", "amount": "100"}
    assert refund_policy.refundable_balance(payment) == 0


@pytest.mark.parametrize("by_staff", [True, False])
def test_a_place_ended_by_staff_and_a_duplicate_seat_open_the_same_case(monkeypatch, by_staff):
    world = World(monkeypatch, "0", 2)
    payment = _ledger(monkeypatch, world)
    _unnamed(world, 50)
    seat, opened = world.seats[0], []
    seat.save, seat.event = lambda **_: None, None
    seat.order.makerspace = None
    monkeypatch.setattr("apps.events.orders_refunds.open_order_due", lambda _order, **kw: opened.append(kw))
    monkeypatch.setattr(orders_settlement, "record", lambda *_a, **_k: None)
    given = {"amount": orders_money_back.owed_for(seat, payment), "given_back": True} if by_staff else {}

    orders_settlement._void_duplicate_seat(seat, actor=None, payment=payment, **given)

    assert (opened[0]["amount"], opened[0]["snapshot"]) == (50, {"unplaced": "50"})


@pytest.mark.parametrize(("after", "case", "item"), [(80, 20, 0), (40, 50, 10)])
def test_a_price_drop_offers_the_sure_part_and_keeps_the_rest_open(monkeypatch, after, case, item):
    """100 paid, 50 of the order's money went back without a place."""
    charge = place_money.ChargeMoney(payment=NS(pk=1, currency="usd"), payer_id=1, paid=D(100), price=D(100),
                                     unknown=D(50), taken=D(50))
    monkeypatch.setattr(place_money, "place_money", lambda _row=None, **_more: [charge])
    monkeypatch.setattr(refund_policy, "refundable_balance", lambda _payment, **_more: D(150))
    monkeypatch.setattr(seat_charges, "type_change_paid", lambda _row: True)
    monkeypatch.setattr(find_tickets, "available", lambda _payment: D(150))
    event = NS(title="Class", starts_at=None, timezone_name="UTC", makerspace=None)

    found = find_tickets._seat(event, NS(pk=9, order_seat=None), after=D(after), currency="usd", used={})

    assert [(row.difference, row.uncovered) for row in found] == [
        (D(amount), uncovered) for amount, uncovered in ((case, False), (item, True)) if amount]


def test_a_cancelled_pass_date_is_not_paid_out_of_money_without_a_place(monkeypatch):
    payment = NS(status="paid_online", tax_snapshot=None, currency="usd")
    charge = place_money.ChargeMoney(payment=payment, payer_id=1, paid=D(100), unknown=D(20), taken=D(20))
    monkeypatch.setattr(orders_settlement, "order_payment", lambda _order, **_more: payment)
    monkeypatch.setattr(orders_refunds, "place_money", lambda **_: [charge])

    assert orders_refunds._occurrence_owed(NS(order=None), D(30)) == 10
