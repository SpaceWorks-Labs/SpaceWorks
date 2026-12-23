"""persona-fx-machines F10: one date rule for "overdue" and the lockout (database-free)."""

from datetime import date, timedelta
from types import SimpleNamespace

from apps.machines.lockout import schedule_blocks
from apps.maintenance.meters import calendar_due

TODAY = date(2026, 12, 19)


def row(next_due, trigger="days"):
    return SimpleNamespace(is_active=True, blocks_use=True, trigger=trigger, next_due=next_due,
                           usage_hours=None, job_count=None)


def test_on_the_due_day_overdue_and_the_lockout_agree():
    due = row(TODAY)
    assert calendar_due(due, TODAY) is True
    assert schedule_blocks(due, TODAY, 0, meters_on=False, reading=lambda: (0, 0)) is True


def test_the_day_before_neither_and_grace_delays_only_the_lockout():
    assert calendar_due(row(TODAY + timedelta(days=1)), TODAY) is False
    late = row(TODAY - timedelta(days=1))
    assert calendar_due(late, TODAY) is True
    assert schedule_blocks(late, TODAY, 2, meters_on=False, reading=lambda: (0, 0)) is False
    assert schedule_blocks(late, TODAY, 1, meters_on=False, reading=lambda: (0, 0)) is True


def test_a_usage_only_schedule_is_never_due_by_date():
    assert calendar_due(row(TODAY - timedelta(days=30), trigger="usage"), TODAY) is False
