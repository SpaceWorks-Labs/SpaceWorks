"""backend-B25-r7: one place's money over every charge. No database."""
from decimal import Decimal as D
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

from apps.events import orders_returned, orders_settlement, place_money as module
from apps.events.models import EventOrder
from apps.payments.models import Refund
from apps.payments.price_drop import open_items


def _payment(pk, member, cases=()):
    return NS(pk=pk, member_id=member, status="paid_online", refund_cases=NS(all=lambda: list(cases)),
              disputes=NS(all=lambda: []))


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
    monkeypatch.setattr(orders_settlement, "order_payment", lambda row: change if getattr(row, "pk", 0) == 5 else first)
    monkeypatch.setattr(orders_settlement, "place_share", lambda *_: D(100))
    monkeypatch.setattr(orders_returned, "returned", lambda *_: orders_returned.Returned())
    monkeypatch.setattr(open_items, "rows_for_registration", lambda *_: {})
    monkeypatch.setattr(open_items, "hand_refunds", lambda *_: D(0))
    monkeypatch.setattr(Refund, "counted_total", classmethod(lambda cls, payment, capture=None: D(0)))

    charges = module.place_money(registration)

    assert [(c.payer_id, c.paid, c.case, c.hand, c.left) for c in charges] == [
        (10, 100, 0, 0, 100), (20, 200, 200, 0, 0)]
