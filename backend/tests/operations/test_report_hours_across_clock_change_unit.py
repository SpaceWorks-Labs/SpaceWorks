"""ci-51977956855: a report window over a summer-time change counts real hours, not wall-clock hours. No database."""
from datetime import date, datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from apps.makerspaces.profile_validation import WEEKDAYS
from apps.operations import reports_bookings, reports_health, reports_j_activity, reports_machine_sessions
from apps.operations.report_date_ranges import CalendarDateRange, elapsed
from apps.operations.reports_ab_common import hours

ZONE = ZoneInfo("America/New_York")
DAYS = [pytest.param(date(2026, 3, 8), 23, id="spring"), pytest.param(date(2026, 11, 1), 25, id="autumn"),
        pytest.param(date(2026, 6, 1), 24, id="plain")]


def bounds(day):
    return (datetime(day.year, day.month, day.day, tzinfo=ZONE),
            datetime(day.year, day.month, day.day + 1, tzinfo=ZONE))


class Rows(list):
    """Enough of a queryset for the builders below."""
    def __getattr__(self, name):
        return lambda *args, **kwargs: self


@pytest.mark.parametrize("day, real", DAYS)
def test_a_local_day_has_its_real_length(day, real):
    start, end = bounds(day)
    assert elapsed(start, end).total_seconds() == real * 3600
    assert hours(start, end) == real


@pytest.mark.parametrize("day, real", DAYS)
def test_the_booking_report_divides_by_the_real_window(monkeypatch, day, real):
    row = {"id": 1, "makerspace_id": 7, "name": "Room", "kind": "room", "is_active": True, "booked_count": 0,
           "completed_count": 0, "no_show_count": 0, "cancelled_count": 0, "upcoming_count": 0,
           "reserved_duration": None, "completed_duration": None}
    monkeypatch.setattr(reports_bookings, "scoped_ids", lambda *args: [7])
    monkeypatch.setattr(reports_bookings.BookableSpace, "objects", Rows([row]))
    record, = reports_bookings.build_booking_utilization(7, date_range=CalendarDateRange(bounds(day))).records
    assert record["window_hours"] == real


@pytest.mark.parametrize("day, real", DAYS)
def test_a_session_report_window_is_counted_in_real_hours(monkeypatch, day, real):
    start, end = reports_machine_sessions.window(bounds(day), datetime(2027, 1, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(reports_machine_sessions, "has_hours", lambda space: False)
    assert (start, end) == bounds(day)
    assert reports_machine_sessions.open_hours(None, start, end) == real


@pytest.mark.parametrize("day, real", DAYS)
def test_presence_hours_count_every_real_hour_once(monkeypatch, day, real):
    start, end = bounds(day)
    monkeypatch.setattr(reports_j_activity.timezone, "now", lambda: datetime(2027, 1, 1, tzinfo=timezone.utc))
    monkeypatch.setattr(reports_j_activity, "area_spaces",
                        lambda pk: [SimpleNamespace(pk=7, timezone="America/New_York")])
    visit = {"started_at": datetime(2026, 1, 1, tzinfo=timezone.utc), "ended_at": None,
             "expires_at": datetime(2026, 12, 31, tzinfo=timezone.utc)}
    monkeypatch.setattr(reports_j_activity.PresenceSession, "objects", Rows())
    monkeypatch.setattr(reports_j_activity, "narrow_user_queryset", lambda *args: Visits([visit]))
    rows = reports_j_activity.build_presence_activity_hours(7, date_range=(start, end)).records
    assert sum(row["declared_presence_seconds"] for row in rows) == real * 3600
    assert sum(row["count"] for row in rows) == real


class Visits(Rows):
    def iterator(self):
        return iter(self)


@pytest.mark.parametrize("day, real", DAYS)
def test_the_fablab_health_window_is_real_too(monkeypatch, day, real):
    row = {"id": 7, "spaces": 1, "bookings": 0, "reserved": None, "upcoming": 0, "no_shows": 0}
    monkeypatch.setattr(reports_health.Makerspace, "objects", Rows([row]))
    record, = reports_health._booking_rows([7], bounds(day), datetime(2027, 1, 1, tzinfo=timezone.utc))
    assert record["_bookings_window_hours"] == real


@pytest.mark.parametrize("day, real", DAYS)
@pytest.mark.parametrize("closes, shut", [("06:00", 18), ("24:00", 0)])
@pytest.mark.parametrize("utc", [False, True])
def test_real_opening_hours_count_real_hours(day, real, closes, shut, utc):
    """00:00 to 06:00 is 5 hours on the 23-hour day and 7 on the 25-hour day."""
    name = WEEKDAYS[day.weekday()]
    space = SimpleNamespace(timezone="America/New_York",
                            opening_hours={"weekly": {name: [{"start": "00:00", "end": closes}]}})
    start, end = bounds(day)
    if utc:
        start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    assert reports_machine_sessions.open_hours(space, start, end) == real - shut
