"""Audit backend-B20 F6: a series keeps the instant the caller chose for its first occurrence."""
from datetime import datetime, timedelta, timezone as dt_timezone

import pytest
from django.utils import timezone

from apps.bookings.services_recurrence import create_recurring_bookings
from tests.bookings.staff_grant_helpers import grant_fixture

pytestmark = pytest.mark.django_db


def test_first_occurrence_in_the_repeated_autumn_hour_is_not_moved_back(monkeypatch):
    tenant, manager, _grantee, room, _grant, member = grant_fixture("manage_reservations", "rec-fold")
    tenant.timezone = "Europe/London"
    tenant.save(update_fields=["timezone"])
    # 25 October 2026: 01:30 happens twice; this is the second one (GMT).
    start = datetime(2026, 10, 25, 1, 30, tzinfo=dt_timezone.utc)
    monkeypatch.setattr(timezone, "now", lambda: start - timedelta(days=3))
    rows = create_recurring_bookings(room, actor=manager, member=member, starts_at=start,
                                     ends_at=start + timedelta(hours=1), count=2)
    assert rows[0]["starts_at"] == start
    assert room.bookings.get(pk=rows[0]["booking_id"]).starts_at == start
