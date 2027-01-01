"""Decision 2265, round 2, without a database: which places are filled, and what one place is still owed."""
from decimal import Decimal as D
from inspect import unwrap
from types import SimpleNamespace as NS

import pytest

from apps.events import orders_money_back, orders_seating, services_registration_state
from apps.events.orders_errors import OrderRefused
from apps.events.orders_returned import Returned


@pytest.mark.parametrize("total, status, balance, back, whole, partly", [
    ("20", "paid_online", "0", {}, True, True),
    ("20", "paid_online", "10", {1: 10}, True, True),
    ("20", "paid_online", "10", {2: 10}, False, False),  # the refund belongs to the other place
    ("20", "paid_online", "16", {1: 4}, False, True),
    ("20", "paid_offline", "20", {}, False, False),
    ("20", "waived", "0", {}, False, False),
    ("0", "paid_online", "0", {}, False, False),
])
def test_which_places_have_no_money_behind_them(monkeypatch, total, status, balance, back, whole, partly):
    locks = []
    monkeypatch.setattr("apps.events.orders_settlement.order_payment",
                        lambda order, locked=False: locks.append(locked) or NS(status=status))
    monkeypatch.setattr("apps.payments.refund_policy.unrefunded_balance", lambda payment, **_more: D(balance))
    monkeypatch.setattr(orders_money_back, "returned", lambda order, payment: _back(back))
    monkeypatch.setattr(orders_money_back, "_shares", lambda order, payment: ({1: D(10), 2: D(10)}, set()))
    monkeypatch.setattr(orders_money_back, "_kept_fee", lambda payment: D(0))
    seat = NS(pk=1, order=NS(total=D(total)))
    assert orders_money_back.money_back(seat) is whole
    assert orders_money_back.money_back(seat, partly=True) is partly
    assert all(locks)  # decided under the lock every refund takes


def _back(places=None, *, lowered=None, **totals):
    back = Returned(**{key: D(value) for key, value in totals.items()})
    back.places.update({pk: D(value) for pk, value in (places or {}).items()})
    back.lower.update({pk: D(value) for pk, value in (lowered or {}).items()})
    return back


@pytest.mark.parametrize("back, void, fee, whole, partly", [
    (_back({1: 9}), set(), 1, True, True),                    # all but the fee the policy keeps
    (_back({1: 8}), set(), 1, False, True),
    (_back({1: 2}, lowered={1: 2}), set(), 0, False, False),  # a price drop keeps the place
    (_back({1: 10}, lowered={1: 2}), set(), 0, True, True),
    (_back(unknown=20), set(), 0, True, True),                # the old refunds reach every place
    (_back(unknown=10), set(), 0, False, True),
    (_back(unknown=10), {2}, 0, False, False),                # and the place that ended took them
])
def test_a_place_follows_only_its_own_money(back, void, fee, whole, partly):
    shares = {1: D(10), 2: D(10)}
    assert orders_money_back.place_is_back(1, back, shares, void, D(fee), partly=False) is whole
    assert orders_money_back.place_is_back(1, back, shares, void, D(fee), partly=True) is partly


def test_the_waitlist_never_confirms_a_place_that_was_paid_back(monkeypatch):
    asked = []
    monkeypatch.setattr(services_registration_state, "_boundary", lambda: None)
    monkeypatch.setattr(services_registration_state, "require_ordinary_transition", lambda row: None)
    monkeypatch.setattr(services_registration_state, "places_back",
                        lambda rows, partly: asked.append(partly) or {row.pk for row in rows})
    assert services_registration_state._promote(None, None, [NS(pk=7)], 1, mode="automatic_fifo") == []
    assert asked == [True]


def test_staff_cannot_confirm_somebody_whose_ticket_was_paid_back(monkeypatch):
    monkeypatch.setattr(orders_money_back, "places_back", lambda rows, partly: {7} if not partly else set())
    with pytest.raises(OrderRefused) as refused:
        orders_money_back.require_place_money(NS(pk=7))
    assert refused.value.code == "place_refunded"


def test_the_sweep_keeps_the_reason_instead_of_filling_a_refunded_place(monkeypatch):
    marked = []
    seat = NS(buyer_seat=True, order=NS())
    monkeypatch.setattr(orders_seating, "_open_seat", lambda event, seat_id: seat)
    monkeypatch.setattr(orders_seating, "mark", lambda row, problem, **kwargs: marked.append(problem))
    monkeypatch.setattr(orders_seating, "fill_buyer_seat", lambda *a, **k: pytest.fail("a refunded place was filled"))
    monkeypatch.setattr(orders_money_back, "money_back", lambda seat, partly=False, **_more: partly)
    assert unwrap(orders_seating._retry)(None, member=None, actor=None, seat_id=1) is False
    assert marked == ["refunded"]


def test_a_refunded_claim_is_explained_to_buyer_and_desk():
    assert orders_seating.problem_code(OrderRefused("place_refunded", "x"), None, None) == "refunded"
    assert "refunded" in dict(orders_seating.PROBLEMS)


@pytest.mark.parametrize("back, void, balance, waiting, expected", [
    (_back(), set(), 21, 0, 10),                 # two places of 10 and a fee of 1: one share, never the fee
    (_back({2: 10}), set(), 11, 0, 10),          # the other place was paid back: this one is still owed in full
    (_back({1: 10}), set(), 11, 0, 0),
    (_back(unknown=10), set(), 11, 0, 0),        # nobody knows whose: never out of the other ticket
    (_back({1: 10}), set(), 21, 10, 0),          # a case for it already waits
    (_back({1: 4}), set(), 17, 0, 6),
    (_back(no_place=1), set(), 20, 0, 10),
    (_back({2: 10}), {2}, 11, 0, 10),
])
def test_what_a_place_given_back_is_still_owed(back, void, balance, waiting, expected):
    assert orders_money_back.owed(1, back, {1: D(10), 2: D(10)}, void, total=D(21), balance=D(balance),
                                  waiting=D(waiting)) == D(expected)
