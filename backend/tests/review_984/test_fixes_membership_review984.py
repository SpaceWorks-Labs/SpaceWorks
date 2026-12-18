"""REVIEW-984 fixes: pause scale, DST-safe resume and the resume sweep without its switch."""
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.db import transaction
from django.utils import timezone

from apps.makerspaces import membership_freeze_services as services
from apps.makerspaces.local_time import to_local
from apps.makerspaces.membership_plan_services import create_term, run_membership_renewals
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipTerm
from apps.makerspaces.models_membership_freeze import MembershipFreeze
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space

pytestmark = [pytest.mark.django_db(transaction=True)]


def _world(slug, **plan_extra):
    space = live_space(slug, MODULE_KEYS)
    admin = make_staff(space, username=f"{slug}-admin")
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="custom_days", custom_days=30,
                                         amount=Decimal("10.00"), currency="usd", **plan_extra)
    return space, admin, plan


def _member(space, admin, plan, name, started_days_ago):
    user = make_member(space, username=name)
    membership = MakerspaceMembership.objects.get(user=user, makerspace=space)
    term = create_term(admin, membership, plan, starts_at=timezone.now() - timedelta(days=started_days_ago),
                       price=plan.amount)
    return membership, term


def test_overdue_frozen_terms_do_not_starve_other_members_in_the_bounded_renewal_queue():
    space, admin, plan = _world("r984-starve", auto_renew=False)
    now = timezone.now()
    for number in range(3):  # long overdue AND paused: oldest-first, they would fill a limit of 2 every hour
        membership, term = _member(space, admin, plan, f"r984-frozen-{number}", 100)
        MembershipFreeze.objects.create(makerspace=space, membership=membership, term=term,
                                        starts_at=now - timedelta(days=80), resume_at=now + timedelta(days=5))
    _, ordinary = _member(space, admin, plan, "r984-ordinary", 45)  # ended 15 days ago, not paused
    counts = run_membership_renewals(limit=2)
    ordinary.refresh_from_db()
    assert ordinary.status == "expired" and counts["expired"] >= 1


def test_resume_keeps_the_terms_local_time_of_day_across_a_dst_change():
    space, admin, plan = _world("r984-dst")
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    membership, term = _member(space, admin, plan, "r984-dst-member", 5)
    zone = ZoneInfo("America/New_York")
    ends = datetime(2027, 3, 5, 18, 0, tzinfo=zone)  # EST, evening
    MembershipTerm.objects.filter(pk=term.pk).update(ends_at=ends)
    paused = timezone.now() - timedelta(days=1)
    freeze = MembershipFreeze.objects.create(makerspace=space, membership=membership, term=term,
                                             starts_at=paused, resume_at=timezone.now() + timedelta(days=1))
    with transaction.atomic():
        moved, shifted = services._shift_terms(admin, membership, freeze, 10, timezone.now())  # clocks change 14 Mar
    term.refresh_from_db()
    local_end = to_local(space, term.ends_at)
    assert (local_end.month, local_end.day, local_end.hour, local_end.minute) == (3, 15, 18, 0)
    assert shifted == timedelta(days=10) - timedelta(hours=1) and moved == [term.pk]
