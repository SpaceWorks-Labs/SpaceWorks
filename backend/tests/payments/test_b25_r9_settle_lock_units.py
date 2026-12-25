"""backend-B25-r9: settling an open item imports the space lock and takes it. No database."""
from types import SimpleNamespace as NS

import pytest
from rest_framework.exceptions import NotFound

from apps.core import lock_order
from apps.payments.price_drop import open_items


def test_settle_takes_the_space_lock_before_it_reads(monkeypatch):
    calls = []
    monkeypatch.setattr(lock_order, "lock_makerspaces", lambda ids, *, role: calls.append((ids, role)))
    monkeypatch.setattr(open_items, "open_items", lambda _space: calls.append("read") or [])

    with pytest.raises(NotFound):
        open_items.settle.__wrapped__(None, NS(pk=3), 1, 2)

    assert calls == [([3], "write"), "read"]
