"""persona-fx-setup F5: a schedule can send the previous calendar month, in the space's own time zone."""
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from apps.operations.views_report_helpers import date_range_from_dates
from apps.operations.report_schedule_services import schedule_inputs
from apps.operations.serializers_report_schedules import ReportScheduleFiltersSerializer


def schedule(zone, **filters):
    return SimpleNamespace(filters=filters, report_key="most-lent", makerspace=SimpleNamespace(timezone=zone))


@pytest.mark.parametrize("zone, now, first, last", [
    ("Asia/Kolkata", datetime(2026, 3, 1, 3, tzinfo=UTC), date(2026, 2, 1), date(2026, 2, 28)),
    # 20:00 UTC on 28 February is already 1 March in India, and still February in New York.
    ("Asia/Kolkata", datetime(2026, 2, 28, 20, tzinfo=UTC), date(2026, 2, 1), date(2026, 2, 28)),
    ("America/New_York", datetime(2026, 2, 28, 20, tzinfo=UTC), date(2026, 1, 1), date(2026, 1, 31)),
    ("UTC", datetime(2027, 1, 15, 9, tzinfo=UTC), date(2026, 12, 1), date(2026, 12, 31)),
])
def test_previous_month_covers_exactly_that_calendar_month(zone, now, first, last):
    date_range, _ = schedule_inputs(schedule(zone, period="previous_month"), now)
    assert date_range == date_range_from_dates(first, last)


def test_a_rolling_window_is_unchanged():
    now = datetime(2026, 3, 1, 3, tzinfo=UTC)
    (start, end), _ = schedule_inputs(schedule("UTC", window_days=7), now)
    assert (end, (end - start).days) == (now, 7)


def test_period_stands_alone():
    assert ReportScheduleFiltersSerializer(data={"period": "previous_month"}).is_valid()
    for other in ({"window_days": 7}, {"start": "2026-02-01"}, {"end": "2026-02-01"}):
        assert not ReportScheduleFiltersSerializer(data={"period": "previous_month", **other}).is_valid()
    assert not ReportScheduleFiltersSerializer(data={"period": "someday"}).is_valid()
