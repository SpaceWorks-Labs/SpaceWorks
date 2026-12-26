"""A membership term's length in days, which prices a free volunteer day, follows the space's calendar. No database."""
from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from apps.makerspaces.membership_plan_types import term_days
from apps.makerspaces.models_membership_terms import LIFETIME_ENDS_AT

ZONE = ZoneInfo("America/New_York")
SPACE = SimpleNamespace(timezone="America/New_York")


def term(start, end):
    """As the database returns it: in UTC."""
    return SimpleNamespace(**{name: datetime(*at, tzinfo=ZONE).astimezone(timezone.utc)
                              for name, at in (("starts_at", start), ("ends_at", end))})


@pytest.mark.parametrize("start, end, days", [
    ((2026, 3, 1), (2026, 4, 1), 31),  # 30 days and 23 hours of real time
    ((2026, 10, 15), (2026, 11, 15), 31),
    ((2026, 5, 1), (2026, 6, 1), 31),
    ((2026, 5, 1, 14), (2026, 5, 3), 1),  # started days are not counted as whole ones
    ((2026, 5, 1, 14), (2026, 5, 1, 18), 1),
])
def test_a_term_has_its_calendar_days(start, end, days):
    assert term_days(SPACE, term(start, end)) == days


@pytest.mark.parametrize("zone", ["America/New_York", "Pacific/Kiritimati"])
def test_a_term_without_an_end_still_has_a_length(zone):
    space, now = SimpleNamespace(timezone=zone), datetime(2026, 5, 1, tzinfo=timezone.utc)
    assert term_days(space, SimpleNamespace(starts_at=now, ends_at=None)) == 365
    assert term_days(space, SimpleNamespace(starts_at=now, ends_at=LIFETIME_ENDS_AT)) > 365
