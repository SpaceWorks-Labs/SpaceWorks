"""B14 r2 F1 without a database: one close per request, and the poll's retry decision."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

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


class Attempts:
    def __init__(self, rows):
        self.rows = rows

    def filter(self, updated_at__gte=None, updated_at__lt=None):
        return Attempts([(pk, at) for pk, at in self.rows
                         if (updated_at__gte is None or at >= updated_at__gte)
                         and (updated_at__lt is None or at < updated_at__lt)])

    def exists(self):
        return bool(self.rows)


@pytest.mark.parametrize("old, fresh, asked", [
    (8, 1, [100, 1, 2, 3, 4]), (8, 7, [100, 101, 102, 103, 1]), (8, 0, [1, 2, 3, 4, 5]), (0, 6, [100, 101, 102, 103, 104]),
])
def test_old_unconfirmable_pages_never_hold_up_a_newly_settled_one(monkeypatch, old, fresh, asked):
    now = timezone.now()
    rows = [(pk, now - timedelta(days=30)) for pk in range(1, old + 1)]
    rows += [(pk, now) for pk in range(100, 100 + fresh)]
    monkeypatch.setattr(terminal_rail_poll, "page",
                        lambda key, found, *, limit: [pk for pk, _ in found.rows][:limit])
    assert terminal_rail_poll.settled_turn("cancelled-checkout", Attempts(rows), now, 5) == asked
