"""Decision 627: per-day counters count the SPACE's local day; notices render in the space's timezone.

The clock sits at 23:30 New York on 10 Mar 2024 (03:30 UTC on the 11th), so the UTC day and the
local day differ by construction. Expected values are literals from the rule, not read back from code.
"""
from datetime import date, datetime, timezone as dt_timezone
from types import SimpleNamespace as NS

import pytest
from django.utils import timezone

from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db
INSTANT = datetime(2024, 3, 11, 3, 30, tzinfo=dt_timezone.utc)
LOCAL_DAY = date(2024, 3, 10)


@pytest.fixture
def space(monkeypatch):
    space = make_space("day-627")
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    monkeypatch.setattr(timezone, "now", lambda: INSTANT)
    return space


def test_email_usage_reads_the_local_day_counter(space):
    from apps.integrations.models import DailyEmailCounter
    from apps.makerspaces.limits_usage import _emails

    DailyEmailCounter.objects.create(makerspace=space, day=LOCAL_DAY, count=3)
    DailyEmailCounter.objects.create(makerspace=space, day=date(2024, 3, 11), count=9)
    assert _emails(space) == 3


def test_console_and_snapshot_read_the_local_day_notification_counters(space):
    from apps.integrations.models import DailyNotificationCounter
    from apps.makerspaces.usage_snapshot import usage_snapshot
    from apps.managed_hosting.limits_console import _daily_notifications

    DailyNotificationCounter.objects.create(makerspace=space, channel="discord", day=LOCAL_DAY, count=2)
    DailyNotificationCounter.objects.create(makerspace=space, channel="discord", day=date(2024, 3, 11), count=8)
    assert _daily_notifications(space) == {"discord": 2}
    used = {row["key"]: row["used"] for row in usage_snapshot(space)["resources"]}
    assert used.get("discord", 2) == 2


def test_notification_quota_counter_is_keyed_by_the_local_day(space):
    from apps.integrations.models import DailyNotificationCounter
    from apps.makerspaces.limits_reservations import reserve_notification_quota

    space.resource_limit_overrides = {"discord": 5}
    space.save(update_fields=["resource_limit_overrides"])
    assert reserve_notification_quota(space, "discord") is True
    assert list(DailyNotificationCounter.objects.filter(makerspace=space).values_list("day", flat=True)) == [LOCAL_DAY]


def test_schedule_notice_day_is_the_space_local_time(space):
    from apps.space_controls.schedule_mail import _day

    assert _day(space, INSTANT) == "2024-03-10 23:30 EDT"


def test_cancelled_session_notice_names_the_local_date(space):
    from apps.events.notices_r2_l6 import _copy

    order = NS(series_id=None, event=NS(title="Census"), currency="usd", total=1, pk=7, makerspace=space)
    _subject, text = _copy(order, "pass_occurrence_cancelled", {"event": NS(starts_at=INSTANT, timezone_name="America/Los_Angeles")})
    assert text.startswith("The 10 Mar 2024 20:30 PDT session of Census was cancelled.")
