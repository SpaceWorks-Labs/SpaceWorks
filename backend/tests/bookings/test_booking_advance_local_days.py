"""Decision 1045 / 627: ``max_booking_advance_days`` is a horizon of CALENDAR days in the space zone.

``enforce_booking_rules`` compared ``starts_at`` with ``now + timedelta(days=N)`` (N * 24 elapsed hours), so a DST change
inside the span moved the last bookable wall time by an hour. The horizon now keeps ``now``'s local wall time.
"""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest
from rest_framework.serializers import ValidationError

from apps.bookings import services_rules, services_schedule

NY = ZoneInfo("America/New_York")
HOUR = timedelta(hours=1)
EDGE = timedelta(microseconds=1)


@pytest.mark.parametrize("name, zone, now, days, horizon_hours", [
    ("spring", "America/New_York", datetime(2026, 3, 5, 12, 0, tzinfo=NY), 7, 7 * 24 - 1),
    ("fall", "America/New_York", datetime(2026, 10, 29, 12, 0, tzinfo=NY), 7, 7 * 24 + 1),
    ("utc_control", "UTC", datetime(2026, 3, 5, 12, 0, tzinfo=UTC), 7, 7 * 24),
])
def test_advance_horizon_is_the_same_local_wall_time(monkeypatch, name, zone, now, days, horizon_hours):
    monkeypatch.setattr(services_schedule, "enforce_opening_hours", lambda *args: None)
    space = NS(makerspace=NS(timezone=zone), min_booking_duration_minutes=15, max_booking_duration_minutes=600,
               booking_lead_time_minutes=60, max_booking_advance_days=days)
    horizon = now.astimezone(UTC) + timedelta(hours=horizon_hours)  # UTC, so the sum is elapsed time, not wall-clock arithmetic
    services_rules.enforce_booking_rules(space, horizon, horizon + HOUR, now)
    with pytest.raises(ValidationError):
        services_rules.enforce_booking_rules(space, horizon + EDGE, horizon + HOUR, now)
