"""backend-B25-r7: one place's money over every charge. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from apps.events import orders_returned, orders_settlement, place_money as module
from apps.events.models import EventOrder
from apps.payments.models import Refund
from apps.payments.price_drop import open_items


def _payment(pk, member, cases=()):
    return NS(pk=pk, member_id=member, status="paid_online", currency="usd", refund_cases=NS(all=lambda: list(cases)),
              disputes=NS(all=lambda: []), tax_snapshot=None)


def test_the_first_ticket_and_a_paid_change_are_each_payers(monkeypatch):
    """Ana bought three at 100; Ben took one over, paid 200 to change it, and changed back."""
    first = _payment(1, member=10)
    waiting = NS(status="open", separate_capture=False, due_amount=D(200), policy_snapshot={})
    change = _payment(2, member=20, cases=[waiting])
    order = NS(seats=NS(count=lambda: 3))
    seat = NS(pk=11, order=order, registration=None)
    registration = NS(pk=77, order_seat=seat, event=NS(makerspace_id=1))
    orders = MagicMock()
    orders.filter.return_value.order_by.return_value = [NS(pk=5, total=D(200))]
    monkeypatch.setattr(EventOrder, "objects", orders)
    monkeypatch.setattr(orders_settlement, "order_payment", lambda row, **_more: change if getattr(row, "pk", 0) == 5 else first)
    monkeypatch.setattr(orders_settlement, "place_share", lambda *_: D(100))
    monkeypatch.setattr(orders_returned, "returned", lambda *_, **_more: orders_returned.Returned())
    monkeypatch.setattr(open_items, "rows_for_registration", lambda *_: {})
    monkeypatch.setattr(open_items, "hand_refunds", lambda *_: D(0))
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, payment, capture=None: D(0)))

    charges = module.place_money(registration)

    assert [(c.payer_id, c.paid, c.case, c.hand, c.left) for c in charges] == [
        (10, 100, 0, 0, 100), (20, 200, 200, 0, 0)]


def test_a_cut_approval_declines_only_what_the_place_did_not_get():
    """Two places were offered 20 each and staff approved 20 of 40: place 11 has its 20, place 12 was refused."""
    shares = [{"source": "price_drop", "item": f"registration:{pk}", "share": "20"} for pk in (77, 78)]
    case = NS(pk=5, status="approved", approved_amount=D(20), due_amount=D(40), policy_snapshot={"shares": shares},
              event_order_dues=NS(all=lambda: []))
    payment, approved = _payment(1, member=10, cases=[case]), {5: {11: D(20), 12: D(0)}}

    assert module._declined(payment, NS(pk=77), NS(pk=11), approved) == 0
    assert module._declined(payment, NS(pk=78), NS(pk=12), approved) == 20


@pytest.mark.parametrize(("addon", "left", "unknown"), [(False, 0, 0), (True, 0, 100)])
def test_a_refund_without_a_name_is_the_only_places(monkeypatch, addon, left, unknown):
    """With an add-on nobody knows whose money it was; it still counts against the place (B25-r9 O5)."""
    monkeypatch.setattr("apps.events.orders_money_back.room_for", lambda *_: D(0))
    payment = _payment(1, member=10)
    order = NS(seats=NS(count=lambda: 1), lines=NS(filter=lambda **_: NS(exists=lambda: addon)))
    monkeypatch.setattr(orders_settlement, "order_payment", lambda _order, **_more: payment)
    monkeypatch.setattr(orders_settlement, "place_share", lambda *_: D(100))
    monkeypatch.setattr(orders_returned, "returned", lambda *_, **_more: orders_returned.Returned(unknown=D(100)))
    monkeypatch.setattr(open_items, "hand_refunds", lambda *_: D(0))
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, payment, capture=None: D(100)))

    charge, = module.place_money(seat=NS(pk=11, order=order, registration=None))

    assert (charge.left, charge.unknown) == (left, unknown)
