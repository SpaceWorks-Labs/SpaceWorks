"""Money that goes back on an order, as one table: tax, several places, the order of the steps. No database.

After every step: never more goes back (or waits) than was charged. At the end: giving every place
back returns exactly what was charged, so nothing owed is forgotten. A new way of returning money is a
new step in `_step`; a new situation is a new row in `ROWS`.
"""
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from apps.events import orders_give_back, orders_money_back, orders_refund_places, orders_returned, orders_settlement
from apps.events import place_money
from apps.payments.exceptions_refunds import RefundCaseConflict

#: (name, tax rate, places at 100 each, steps)
ROWS = [
    ("cancel one of two", "0", 2, [("back", 1)]),
    ("cancel one of two, tax on top", "0.18", 2, [("back", 1)]),
    ("desk pays a place in full by hand", "0.18", 2, [("hand", 1, "118")]),
    ("part by hand, then the place is given back", "0.18", 2, [("hand", 1, "50"), ("back", 1)]),
    ("given back, then the other paid by hand", "0.18", 3, [("back", 1), ("hand", 2, "118")]),
    ("the buyer cancels, tax on top", "0.18", 3, [("cancel", 1)]),
    ("the buyer cancels after the place was paid by hand", "0", 3, [("hand", 2, "100"), ("cancel", 2)]),
    ("part by hand, then the buyer cancels", "0.18", 3, [("hand", 1, "50"), ("cancel", 1)]),
]


class World:
    def __init__(self, monkeypatch, rate, places):
        share, charged = D(100), D(100) * (1 + D(rate))
        monkeypatch.setattr(orders_settlement, "place_share", lambda *_: share)
        self.seats = [NS(pk=pk, status="claimed", order=NS(kind="tickets")) for pk in range(1, places + 1)]
        self.payment = NS(currency="inr", amount=charged * places, tax_snapshot=None if rate == "0" else {
            "inclusive": False, "entered_amount": str(share * places),
            "figures": {"gross": str(charged * places), "taxable": str(share * places)}})
        self.refunds, self.cases, self.names, self.price = [], [], {}, charged

    def returned(self):
        return orders_returned.tally(self.refunds, self.cases, self.names, {})

    def shares(self):
        order = NS(seats=NS(select_related=lambda *_: self.seats))
        return orders_money_back._shares(order, self.payment)

    def total_back(self):
        counted = sum((row.amount for row in self.refunds), D(0))
        return counted + sum((case.due_amount for case in self.cases), D(0))

    def _step(self, way, seat_id, amount=None):
        seat = self.seats[seat_id - 1]
        if way == "hand":  # staff refund directly and choose the place
            parts = orders_refund_places._spread(D(amount), [seat], self.payment, self.returned())
            pk = len(self.refunds) + 1
            self.refunds.append(NS(pk=pk, amends_id=None, status="succeeded", capture_payment_key="",
                                   amount=D(amount)))
            self.names[pk] = [(seat_pk, part, False) for seat_pk, part in parts]
            return
        if way == "cancel":  # the holder cancels in time: the whole share, less what already went back
            back = self.returned()
            charge = place_money.ChargeMoney(
                payment=self.payment, payer_id=1, paid=self.price, price=D(100), hand=back.by_hand(seat_id),
                case=back.of(seat_id) - back.by_hand(seat_id))
            for _charge, due in orders_give_back.cancellation_shares([charge], self.price, D(1)):
                self._open(seat_id, due)
            seat.status = "void"
            return
        shares, void = self.shares()  # "back": the place is cancelled or given back, a case opens
        due = orders_money_back.owed(seat_id, self.returned(), shares, void, total=self.payment.amount,
                                     balance=self.payment.amount - sum((r.amount for r in self.refunds), D(0)),
                                     waiting=sum((case.due_amount for case in self.cases), D(0)))
        seat.status = "void"
        self._open(seat_id, due)

    def _open(self, seat_id, due):
        dues = [NS(pk=seat_id, seat_id=seat_id, kind="seat_cancelled", amount=due)]
        self.cases.append(NS(pk=len(self.cases) + 1, status="open", refund_id=None, due_amount=due,
                             policy_snapshot={}, separate_capture=False, event_order_dues=NS(all=lambda dues=dues: dues)))


@pytest.mark.parametrize(("name", "rate", "places", "steps"), ROWS, ids=[row[0] for row in ROWS])
def test_returned_money(monkeypatch, name, rate, places, steps):
    world = World(monkeypatch, rate, places)

    for step in steps:
        world._step(*step)
        assert world.total_back() <= world.payment.amount
        assert all(world.returned().of(seat.pk) <= world.price for seat in world.seats)
    for seat in world.seats:
        if seat.status != "void":
            world._step("back", seat.pk)

    assert world.total_back() == world.payment.amount


def test_the_screen_shows_the_price_with_its_tax(monkeypatch):
    world = World(monkeypatch, "0.18", 2)
    seat = NS(pk=1, line=NS(label="Class"), status="claimed", attendee_email="", order=NS(kind="tickets"))

    assert D(orders_refund_places._choices([seat], world.payment, world.returned())[0]["price"]) == 118


def test_a_full_refund_by_hand_ends_the_place(monkeypatch):
    world = World(monkeypatch, "0.18", 2)
    world._step("hand", 1, "118")
    shares, void = world.shares()

    assert world.names[1] == [(1, D("118"), False)]
    assert orders_money_back.place_is_back(1, world.returned(), shares, void, D(0), partly=False)


@pytest.mark.parametrize(("seats", "addon", "only"), [(1, False, True), (1, True, False), (2, False, False)])
def test_money_is_known_to_be_the_tickets_only_without_an_add_on(seats, addon, only):
    order = NS(seats=NS(count=lambda: seats), lines=NS(filter=lambda **_: NS(exists=lambda: addon)))

    assert orders_returned.one_place_only(order) is only


def test_money_named_for_none_leaves_the_place_fillable(monkeypatch):
    world = World(monkeypatch, "0", 1)
    world.refunds.append(NS(pk=1, amends_id=None, status="succeeded", capture_payment_key="", amount=D(10)))
    world.names[1] = [(None, D(10), False)]
    shares, void = world.shares()

    assert not orders_money_back.place_is_back(1, world.returned(), shares, void, D(0), partly=True)


@pytest.mark.parametrize("decided", [None, "declined", "approved"])
def test_a_place_whose_money_waits_takes_no_direct_refund(monkeypatch, decided):
    world = World(monkeypatch, "0", 2)
    world._step("back", 1)
    if decided:
        world.cases[0].status = decided
    back = world.returned()

    orders_refund_places._refuse_waiting(world.payment, [2], back)  # another place goes through
    if decided:
        orders_refund_places._refuse_waiting(world.payment, [1], back)
        return
    with pytest.raises(RefundCaseConflict) as refused:
        orders_refund_places._refuse_waiting(world.payment, [1], back)

    assert refused.value.detail["code"] == "refund_waiting_for_place"
    assert str(refused.value.detail["case_id"]) == "1"
