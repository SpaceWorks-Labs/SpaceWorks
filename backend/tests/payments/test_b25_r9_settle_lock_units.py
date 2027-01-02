"""backend-B25-r9 and B14-r6 F4: settling takes the space lock that lets one in at a time. No database.

Without `serialize` the lock is `FOR KEY SHARE`, which two settles hold together: both read the same amount.
`test_open_item_settle_race_pg.py` shows it on PostgreSQL."""
from unittest.mock import create_autospec
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import NotFound

from apps.core import lock_order
from apps.payments.price_drop import open_items


def test_settle_takes_the_space_lock_before_it_reads(monkeypatch):
    calls = []
    monkeypatch.setattr(lock_order, "lock_makerspaces", lambda ids, *, role, serialize=False, **_more: calls.append((ids, role, serialize)))
    monkeypatch.setattr(open_items, "open_items", lambda _space: calls.append("read") or [])

    with pytest.raises(NotFound):
        open_items.settle.__wrapped__(None, NS(pk=3), 1, 2)

    assert calls == [([3], "write", True), "read"]


def test_the_second_settle_finds_nothing_left(monkeypatch):
    """What the lock leaves for the second one: the first row is there, so the item is gone. One row, not two."""
    item = {"registration_id": 1, "payment_id": 2, "amount": "20", "currency": "usd"}
    recorded = []
    monkeypatch.setattr(lock_order, "lock_makerspaces", create_autospec(lock_order.lock_makerspaces, return_value=None))
    monkeypatch.setattr(open_items, "open_items", lambda _space: [] if recorded else [item])
    monkeypatch.setattr(open_items.Payment, "objects", NS(get=lambda pk: NS(pk=pk)))
    monkeypatch.setattr(open_items.audit, "record", lambda *_args, meta=None, **_kwargs: recorded.append(meta["amount"]))

    open_items.settle.__wrapped__(None, NS(pk=3), 1, 2, "20")
    with pytest.raises(NotFound):
        open_items.settle.__wrapped__(None, NS(pk=3), 1, 2, "20")

    assert recorded == ["20"]
