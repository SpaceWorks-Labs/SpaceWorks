"""Decision 2265, round 2, without a database: which places are filled, and what one place is still owed."""
from decimal import Decimal as D
from inspect import unwrap
from types import SimpleNamespace as NS

import pytest

from apps.events import orders_money_back, orders_seating
from apps.events.orders_errors import OrderRefused


@pytest.mark.parametrize("total, status, balance, unassigned, whole, partly", [
    ("20", "paid_online", "0", True, True, True),
    ("20", "paid_online", "10", True, False, True),
    ("20", "paid_online", "10", False, False, False),  # the refund belongs to a place given back before
    ("20", "paid_offline", "20", False, False, False),
    ("20", "waived", "0", False, False, False),
    ("0", "paid_online", "0", False, False, False),
])
def test_which_orders_have_no_money_behind_their_places(monkeypatch, total, status, balance, unassigned, whole, partly):
    locks = []
    monkeypatch.setattr("apps.events.orders_settlement.order_payment",
                        lambda order, locked=False: locks.append(locked) or NS(status=status))
    monkeypatch.setattr("apps.payments.refund_policy.refundable_balance", lambda payment: D(balance))
    monkeypatch.setattr(orders_money_back, "_unassigned_refund", lambda payment: unassigned)
    order = NS(total=D(total))
    assert orders_money_back.money_back(order) is whole
    assert orders_money_back.money_back(order, partly=True) is partly
    assert all(locks)  # decided under the lock every refund takes


def test_the_sweep_keeps_the_reason_instead_of_filling_a_refunded_place(monkeypatch):
    marked = []
    seat = NS(buyer_seat=True, order=NS())
    monkeypatch.setattr(orders_seating, "_open_seat", lambda event, seat_id: seat)
    monkeypatch.setattr(orders_seating, "mark", lambda row, problem, **kwargs: marked.append(problem))
    monkeypatch.setattr(orders_seating, "fill_buyer_seat", lambda *a, **k: pytest.fail("a refunded place was filled"))
    monkeypatch.setattr(orders_money_back, "money_back", lambda order, partly=False: partly)
    assert unwrap(orders_seating._retry)(None, member=None, actor=None, seat_id=1) is False
    assert marked == ["refunded"]


def test_a_refunded_claim_is_explained_to_buyer_and_desk():
    assert orders_seating.problem_code(OrderRefused("place_refunded", "x"), None, None) == "refunded"
    assert "refunded" in dict(orders_seating.PROBLEMS)


@pytest.mark.parametrize("balance, waiting, owed", [
    ("21", None, "10"),   # two places of 10 and a fee of 1: one share, never the fee
    ("11", None, "0"),    # 10 went back by hand: what is left is the other ticket's
    ("21", "10", "0"),    # a case for it already waits
    ("16", None, "5"),
])
def test_what_a_place_given_back_is_still_owed(monkeypatch, balance, waiting, owed):
    void = NS(filter=lambda **k: NS(select_related=lambda *a: []))
    monkeypatch.setattr("apps.events.orders_settlement.place_share", lambda seat, payment: D("10"))
    monkeypatch.setattr("apps.payments.refund_policy.refundable_balance", lambda payment: D(balance))
    monkeypatch.setattr("apps.payments.models.RefundCase.objects", NS(filter=lambda **k: NS(
        aggregate=lambda **k: {"total": waiting and D(waiting)})))
    payment = NS(status="paid_online", amount=D("21"))
    assert orders_money_back.owed_for(NS(order=NS(seats=void)), payment) == D(owed)
