"""A schedule set before a space moved never deletes it (backend-B07-r8 P4). No database."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from apps.space_controls import services_schedule
from apps.tenant_migration import moved_out_notice

MOVED = datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("told, scheduled_at, dropped", [
    ({"moved_at": MOVED}, MOVED - timedelta(days=1), True),
    ({"moved_at": MOVED}, None, True),
    ({"moved_at": MOVED}, MOVED + timedelta(days=1), False),
    (None, MOVED - timedelta(days=1), False),
])
def test_only_a_schedule_from_before_the_move_is_cleared(monkeypatch, told, scheduled_at, dropped):
    cleared, audited = [], []
    monkeypatch.setattr(moved_out_notice, "moved_out", lambda space: told)
    monkeypatch.setattr(services_schedule, "_clear", cleared.append)
    monkeypatch.setattr(services_schedule.audit, "record", lambda *a, **k: audited.append(k["meta"]))
    state = SimpleNamespace(scheduled_at=scheduled_at)
    assert services_schedule._dropped_for_move(object(), state) is dropped
    assert cleared == ([state] if dropped else [])
    assert audited == ([{"reason_code": "space_moved"}] if dropped else [])
