"""Decision 960 integration: the plan's renewal smart group (FEAT-RENEWAL) and reminder targeting (FEAT-MESSAGING)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.groupings import assign, services
from apps.groupings.models import SmartGroup
from apps.integrations.reminder_routing import eligible_memberships
from apps.makerspaces.membership_renewal_conditions import renewal_group_eligible
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.django_db]
NOW = timezone.now()


@pytest.fixture
def world():
    space = live_space("seam-space", MODULE_KEYS)
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.groupings"})
    space.save()
    admin = make_staff(space, username="seam-admin")
    region = services.create_dimension(admin, space, name="Region")
    north = services.create_value(admin, region, name="North")
    south = services.create_value(admin, region, name="South")
    group = SmartGroup.objects.create(makerspace=space, name="North only", definition={
        "field": "grouping", "dimension": region.pk, "op": "in", "value": [north.pk]})
    plan = MembershipPlan.objects.create(makerspace=space, name="P", slug="p", interval="monthly", amount=0,
                                         renewal_smart_group=group)
    open_plan = MembershipPlan.objects.create(makerspace=space, name="Open", slug="open", interval="monthly", amount=0)
    rows = {}
    for key, value, chosen in (("north", north, plan), ("south", south, plan), ("open", south, open_plan)):
        user = make_member(space, username=f"seam-{key}")
        row = MakerspaceMembership.objects.get(makerspace=space, user=user)
        MembershipTerm.objects.create(membership=row, plan=chosen, starts_at=NOW - timedelta(days=30),
                                      ends_at=NOW + timedelta(days=5))
        assign.set_member_value(admin, row, region.pk, value.pk)
        rows[key] = row
    return space, plan, open_plan, group, rows


def test_renewal_eligibility_follows_the_plans_smart_group(world):
    _, plan, open_plan, _, rows = world
    assert renewal_group_eligible(rows["north"], plan) is True
    assert renewal_group_eligible(rows["south"], plan) is False
    assert renewal_group_eligible(rows["south"], open_plan) is True  # no group = everyone


def test_archived_group_fails_closed_and_switch_off_is_dormant(world):
    space, plan, _, group, rows = world
    group.archived_at = NOW
    group.save()
    plan.refresh_from_db()
    assert renewal_group_eligible(rows["north"], plan) is False
    space.enabled_features = [f for f in space.enabled_features if f != "membership.groupings"]
    space.save()
    rows["north"].refresh_from_db()
    assert renewal_group_eligible(rows["north"], plan) is True


def test_reminders_skip_members_their_plan_will_not_renew(world):
    space, _, _, _, rows = world
    for kind in ("renewal_due", "grace_ending", "lapsed"):
        assert set(eligible_memberships(space, kind)) == {rows["north"], rows["open"]}
    # Payment and application nudges are not group-scoped.
    assert set(eligible_memberships(space, "payment_pending")) == set(rows.values())


def test_reminders_target_everyone_when_the_switch_is_off(world):
    space, *_, rows = world
    space.enabled_features = [f for f in space.enabled_features if f != "membership.groupings"]
    space.save()
    assert set(eligible_memberships(space, "renewal_due")) == set(rows.values())
