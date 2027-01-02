"""Decision 1045 / 627: a quote is valid for 7 CALENDAR days in the space zone.

``send_quote`` used ``now + timedelta(days=QUOTE_VALID_DAYS)`` (168 elapsed hours), which moves the shown expiry wall time
by an hour when a DST change lies inside the week. Only newly sent quotes change.
"""
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone

from apps.machines import job_policy, service_workflow_review as review
from apps.makerspaces.models import Makerspace
from tests.machines.eta_helpers import job, owner, world
from tests.machines.test_job_flow import priced

pytestmark = pytest.mark.django_db
NY = ZoneInfo("America/New_York")


@pytest.mark.parametrize("name, zone, sent_local, elapsed_hours", [
    ("spring", "America/New_York", datetime(2026, 3, 5, 12, 0, tzinfo=NY), 7 * 24 - 1),
    ("fall", "America/New_York", datetime(2026, 10, 29, 12, 0, tzinfo=NY), 7 * 24 + 1),
    ("utc_control", "UTC", datetime(2026, 3, 5, 12, 0, tzinfo=UTC), 7 * 24),
])
def test_quote_expiry_keeps_the_local_wall_time(monkeypatch, name, zone, sent_local, elapsed_hours):
    w = priced(world("quote-days-" + name))
    Makerspace.objects.filter(pk=w.space.pk).update(timezone=zone)
    row = job(w, "Quote " + name, member=owner("qd"))
    monkeypatch.setattr(timezone, "now", lambda: sent_local)
    quoted = review.send_quote(row, w.staff, estimated_minutes=20)
    expected_wall = (sent_local + timedelta(days=job_policy.QUOTE_VALID_DAYS)).replace(tzinfo=None)
    assert quoted.quote_expires_at.astimezone(ZoneInfo(zone)).replace(tzinfo=None) == expected_wall, (name, quoted.quote_expires_at)
    assert quoted.quote_expires_at - sent_local == timedelta(hours=elapsed_hours)
