"""persona-fx-machines r2 F5 / r3 F2: both maintenance reports count "overdue" with the tile's date rule.

`maintenance.meters.calendar_due_q`: a calendar schedule is overdue from its due day on, and a usage-only
schedule is never overdue by date (reports carry no meter reading, so they stay date-only).

Each report test adds one schedule at a time and checks the figure after each: step 1 (a `days` schedule due
today) gives 0 on HEAD's old `next_due__lt=today`; step 2 (a usage-only schedule due a month ago) gives 2 on a
rule that drops the trigger clause (`next_due__lte` alone); step 3 (due tomorrow) never counts.
"""
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.maintenance.models import MaintenanceLog, MaintenanceSchedule
from apps.operations.reports_health import _maintenance_rows
from apps.operations.reports_machine_maintenance_v2 import build_maintenance_activity
from tests.maintenance.l16_helpers import world

pytestmark = pytest.mark.django_db
DAY, EDGE = timedelta(days=1), timedelta(microseconds=1)


def _today(w):
    return timezone.now().astimezone(ZoneInfo(w.space.timezone)).date()


def _steps(w, today):
    """The three schedules, one per step, each with the overdue figure the calendar rule gives after it."""
    yield MaintenanceSchedule(machine=w.machine, description="Clean the lens", interval_days=7,
                              next_due=today, trigger="days"), 1
    yield MaintenanceSchedule(machine=w.machine, description="Replace the tube", interval_days=30,
                              next_due=today - timedelta(days=30), trigger="usage", usage_hours=500), 1
    yield MaintenanceSchedule(machine=w.machine, description="Check the belts", interval_days=7,
                              next_due=today + DAY, trigger="days"), 1


def test_health_report_counts_the_due_day_and_never_a_usage_only_schedule():
    w = world("fx-report-overdue-health")
    today = _today(w)
    for step, (schedule, overdue) in enumerate(_steps(w, today), start=1):
        schedule.save()
        [row] = _maintenance_rows([w.space.pk], None, today)
        assert row["maintenance_overdue_schedules"] == overdue, (step, schedule.description)


def test_maintenance_activity_counts_the_due_day_and_never_a_usage_only_schedule():
    w = world("fx-report-overdue-activity")
    for step, (schedule, overdue) in enumerate(_steps(w, _today(w)), start=1):
        schedule.save()
        result = build_maintenance_activity(w.space.pk, actor=w.manager)
        [snapshot] = [row for row in result.records if row["period"] is None and row["machine_id"] == w.machine.pk]
        assert (snapshot["active_schedules"], snapshot["overdue_schedules"]) == (step, overdue), (step, schedule.description)


def test_health_rows_count_logs_in_the_half_open_window_and_never_a_stranger_spaces_rows():
    """Restored from the round 27 shard 06 census case `health_rows` (decision 244: tests are never deleted).

    It left the D04 `CASES` with r2 F5, because `_maintenance_rows` lost its own time signal; it stays out of them.
    """
    own, stranger = world("fx-health-rows-own"), world("fx-health-rows-stranger")
    start = datetime(2026, 11, 3, 4, 0, tzinfo=dt_timezone.utc)
    end, today = start + DAY, start.date()

    def figures():
        rows = {row["makerspace_id"]: row for row in _maintenance_rows([own.space.pk, stranger.space.pk], (start, end), today)}
        return rows[own.space.pk]["maintenance_logs"], rows[own.space.pk]["maintenance_overdue_schedules"]

    # A stranger's in-window log and overdue schedule are there from the start, and never count for `own`.
    MaintenanceLog.objects.create(machine=stranger.machine, performed_at=start, summary="stranger")
    MaintenanceSchedule.objects.create(machine=stranger.machine, description="stranger", interval_days=7, next_due=today - DAY)
    assert figures() == (0, 0)
    logs = 0
    for at, counted in ((start - EDGE, False), (start, True), (end - EDGE, True), (end, False)):
        MaintenanceLog.objects.create(machine=own.machine, performed_at=at, summary="own")
        MaintenanceLog.objects.create(machine=stranger.machine, performed_at=at, summary="stranger")
        logs += counted
        assert figures()[0] == logs, at
    overdue = 0
    for due, counts in ((today - DAY, True), (today, True), (today + DAY, False)):  # due today counts (decision 2166)
        MaintenanceSchedule.objects.create(machine=own.machine, description="own", interval_days=7, next_due=due)
        MaintenanceSchedule.objects.create(machine=stranger.machine, description="stranger", interval_days=7, next_due=due)
        overdue += counts
        assert figures() == (logs, overdue), due
