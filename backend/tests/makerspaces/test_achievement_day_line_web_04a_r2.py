"""line-web-04a-r2 F1: the server accepts the member's own day for every zone and still refuses a real future date.

The picker offers the person's own day (decision 2236). The server does not know their zone, so it refuses only a
day that has not begun anywhere (UTC+14). Database-free: the serializer is validated without saving.
"""

from datetime import datetime, timezone as dt_timezone
from unittest import mock

import pytest

from apps.makerspaces.account_profile_children_views import AchievementSerializer


def _valid(day, now, makerspace=None):
    with mock.patch("django.utils.timezone.now", return_value=now):
        serializer = AchievementSerializer(data={"title": "Won", "achieved_on": day}, context={"makerspace": makerspace})
        return serializer.is_valid()


@pytest.mark.parametrize("now, own_day", [
    (datetime(2026, 12, 18, 20, 30, tzinfo=dt_timezone.utc), "2026-12-19"),  # India, 02:00 on the 19th
    (datetime(2026, 12, 18, 10, 30, tzinfo=dt_timezone.utc), "2026-12-19"),  # Kiritimati (UTC+14), 00:30 on the 19th
    (datetime(2026, 3, 29, 0, 30, tzinfo=dt_timezone.utc), "2026-03-29"),    # Europe's spring clock change
])
def test_the_members_own_day_is_accepted_in_every_zone(now, own_day):
    assert _valid(own_day, now)


def test_the_legacy_space_route_accepts_a_member_east_of_the_space():
    space = object()  # the space's zone no longer limits the member's own day
    assert _valid("2026-12-19", datetime(2026, 12, 18, 20, 30, tzinfo=dt_timezone.utc), makerspace=space)


def test_a_day_that_has_begun_nowhere_is_still_refused():
    now = datetime(2026, 12, 18, 20, 30, tzinfo=dt_timezone.utc)  # 10:30 on the 19th in UTC+14
    assert not _valid("2026-12-20", now)
    assert not _valid("2027-01-01", now)
