"""Decision 1045 / 627: a new programme's claim window closes 30 CALENDAR days in the space zone after the event ends.

``programme_workflow.create_or_get`` used ``ends_at + timedelta(days=30)`` (720 elapsed hours), which drifts the due wall
time by an hour when a DST change lies inside the window. Only newly computed deadlines change.
"""
from datetime import UTC, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from apps.event_reimbursements import programme_workflow
from apps.event_reimbursements.config_models import ReimbursementProgramme
from apps.events.models import Event
from tests.event_reimbursements.conftest import cmd, keyless_setup

pytestmark = pytest.mark.django_db
NY = ZoneInfo("America/New_York")


@pytest.mark.parametrize("name, zone, ends_local, elapsed_hours", [
    # US spring change Sun 2026-03-08: the window crosses it, so it is 30 * 24 - 1 hours.
    ("spring", "America/New_York", datetime(2026, 3, 1, 18, 0, tzinfo=NY), 30 * 24 - 1),
    # US fall change Sun 2026-11-01: 30 * 24 + 1 hours.
    ("fall", "America/New_York", datetime(2026, 10, 20, 18, 0, tzinfo=NY), 30 * 24 + 1),
    ("utc_control", "UTC", datetime(2026, 3, 1, 18, 0, tzinfo=UTC), 30 * 24),
])
def test_claim_due_at_keeps_the_local_wall_time(world, name, zone, ends_local, elapsed_hours):
    world.space.timezone = zone
    world.space.save(update_fields=["timezone"])
    event = Event.objects.create(
        makerspace=world.space, title="Window " + name + uuid4().hex[:4], starts_at=ends_local - timedelta(hours=2),
        ends_at=ends_local, status="published", is_public=True, location="Workshop", location_kind="indoor",
        registration_audience="accounts")
    with keyless_setup():
        created = programme_workflow.create_or_get(
            request=world.finance, event_id=event.pk, data=cmd(currency="INR", initial_total_minor=1000, initial_settings={}))
    assert created["created"] is True
    due = ReimbursementProgramme.objects.get(event=event).claim_due_at
    zone_info = ZoneInfo(zone)
    expected_wall = (ends_local + timedelta(days=30)).replace(tzinfo=None)
    assert due.astimezone(zone_info).replace(tzinfo=None) == expected_wall, (name, due)
    assert due - ends_local == timedelta(hours=elapsed_hours)
