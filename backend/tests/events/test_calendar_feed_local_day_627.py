"""Decision 627: the all-day "membership ends" date is the makerspace-local day, not the server's."""
from datetime import datetime, timezone as dt_timezone

import pytest

from apps.events.calendar_feed_combined import _term_end_components
from apps.makerspaces.models import MembershipPlan, MembershipTerm
from apps.makerspaces.module_install import install_module
from tests.accounts.account_factories import make_membership
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("zone,ends,expected", [
    # 23:30 UTC on the 14th is already the 15th in Kolkata, still the 14th in Los Angeles.
    ("Asia/Kolkata", datetime(2099, 3, 14, 23, 30, tzinfo=dt_timezone.utc), "2099-03-15"),
    ("America/Los_Angeles", datetime(2099, 3, 14, 23, 30, tzinfo=dt_timezone.utc), "2099-03-14"),
    # 01:00 UTC on the 15th is still the 14th in Los Angeles.
    ("America/Los_Angeles", datetime(2099, 3, 15, 1, 0, tzinfo=dt_timezone.utc), "2099-03-14"),
])
def test_membership_end_day_is_the_spaces_local_day(zone, ends, expected):
    space = make_space("cal-local-" + zone[:4].lower())
    space.timezone = zone
    space.save(update_fields=["timezone"])
    install_module(space, "membership")
    user = make_member("cal-local-user-" + zone[:4].lower(), space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Annual", interval="yearly", amount=10)
    MembershipTerm.objects.create(membership=make_membership(user, space), plan=plan,
                                  starts_at=datetime(2098, 1, 1, tzinfo=dt_timezone.utc), ends_at=ends)
    components = _term_end_components(space, user)
    assert [str(component.get("dtstart").dt) for component in components] == [expected]
