"""B14 r2 F1 without a database: one close per request, and the poll's retry decision."""
from types import SimpleNamespace

import pytest

from apps.payments import reconciliation_rail, terminal_rail_poll


def test_only_one_close_is_queued_per_transaction(monkeypatch):
    queued = []
    conn = SimpleNamespace(run_on_commit=queued)
    monkeypatch.setattr(reconciliation_rail.transaction, "get_connection", lambda: conn)
    monkeypatch.setattr(reconciliation_rail.transaction, "on_commit",
                        lambda work, robust=False: queued.append((set(), work, robust)))
    for name in ("first", "second"):
        reconciliation_rail.try_one_close_after_commit(lambda: name)
    assert len(queued) == 1 and queued[0][2] is True


@pytest.mark.parametrize("result, closes, confirmed", [
    (None, None, False),  # the provider could not say: ask again
    (SimpleNamespace(closed=True, failed_page=""), None, True),
    (SimpleNamespace(closed=False, failed_page=""), False, False),
    (SimpleNamespace(closed=False, failed_page=""), True, True),
])
def test_a_page_is_done_with_only_once_the_provider_confirms(monkeypatch, result, closes, confirmed):
    recorded = []
    monkeypatch.setattr(terminal_rail_poll, "record_confirmed_closure", lambda pk: recorded.append(pk) or True)
    monkeypatch.setattr(reconciliation_rail, "close_rail_unlocked",
                        lambda payment, **_: SimpleNamespace(closed=closes, expired_at=None))
    monkeypatch.setattr(terminal_rail_poll, "Payment", SimpleNamespace(
        objects=SimpleNamespace(filter=lambda **_: SimpleNamespace(update=lambda **_: 1))))
    assert terminal_rail_poll.close_settled_page(SimpleNamespace(pk=4), result) is confirmed
    assert recorded == ([4] if confirmed else [])
