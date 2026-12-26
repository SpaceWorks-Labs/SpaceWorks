"""backend-B25-r8 F2 (and B14-r6 F4): which open items returned money closes. No database."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal as D
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest

from apps.events import orders_returned
from apps.payments.models import Refund
from apps.payments.price_drop import open_items

T = datetime(2026, 1, 1, tzinfo=timezone.utc)
RECORDED, SETTLED = open_items.RECORDED, open_items.SETTLED


def _at(hour):
    return T + timedelta(hours=hour)


def _row(hour, action, amount):
    return NS(created_at=_at(hour), action=action, meta={"amount": str(amount)})


@pytest.mark.parametrize(("rows", "refunds", "owed", "settled"), [
    ([_row(1, RECORDED, 20)], [(_at(2), D(20))], 0, 0),
    ([_row(2, RECORDED, 20)], [(_at(1), D(20))], 20, 0),  # a refund never eats a later record
    ([_row(1, RECORDED, 20), _row(2, SETTLED, 20), _row(4, RECORDED, 15)], [(_at(3), D(20))], 15, 0),
    ([_row(1, RECORDED, 20), _row(2, SETTLED, 20)], [], 0, 20),
    ([_row(1, RECORDED, 25), _row(2, SETTLED, 5)], [(_at(3), D(8))], 17, 0),  # 5 of the 8 is the settled money
])
def test_replay(rows, refunds, owed, settled):
    standing = open_items.replay(rows, refunds)

    assert (standing.open, standing.settled) == (owed, settled)


@pytest.mark.parametrize(("seats", "named", "counted"), [
    (3, {1: [(12, D(20), False)]}, [(_at(1), D(20))]),  # names place 12
    (3, {1: [(11, D(20), False)]}, []),  # names another place
    (1, {1: [(None, D(20), False)]}, []),  # a T-shirt: no place
    (1, {}, [(_at(1), D(20))]),  # a one-place order, never tied to anything
    (3, {}, []),
])
def test_a_hand_refund_counts_for_the_place_it_is_about(monkeypatch, seats, named, counted):
    rows = MagicMock()
    rows.filter.return_value.exclude.return_value.order_by.return_value = [NS(pk=1, created_at=_at(1), amount=D(20))]
    rows.filter.return_value.values_list.return_value = [(1, None, _at(1))]
    monkeypatch.setattr(Refund, "objects", rows)
    monkeypatch.setattr(orders_returned, "named_places", lambda _payment: named)
    seat = NS(pk=12, order=NS(seats=NS(count=lambda: seats), lines=MagicMock(**{"filter.return_value.exists.return_value": False})))

    assert open_items.place_refunds(NS(pk=5), seat) == counted


@pytest.mark.parametrize("seat", [None, NS(pk=12, order=NS(
    seats=NS(count=lambda: 1), lines=MagicMock(**{"filter.return_value.exists.return_value": False})))])
def test_a_corrected_receipt_keeps_the_time_of_its_refund(monkeypatch, seat):
    """20 refunded, 20 recorded as open, then only the receipt number is corrected: the 20 stays open."""
    rows = MagicMock()
    rows.filter.return_value.exclude.return_value.order_by.return_value = [NS(pk=2, created_at=_at(3), amount=D(20))]
    rows.filter.return_value.values_list.return_value = [(1, None, _at(1)), (2, 1, _at(3))]
    monkeypatch.setattr(Refund, "objects", rows)
    monkeypatch.setattr(orders_returned, "named_places", lambda _payment: {})

    refunds = open_items.place_refunds(NS(pk=5), seat)

    assert refunds == [(_at(1), D(20))]
    assert open_items.replay([_row(2, RECORDED, 20)], refunds).open == 20
