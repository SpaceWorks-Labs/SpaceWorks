"""REVIEW-984: membership pause policy."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan
from tests.accounts.account_factories import make_staff
from tests.events.checkin_helpers import make_member
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import authenticated_client

pytestmark = [pytest.mark.django_db(transaction=True)]


def test_a_member_cannot_end_a_pause_that_staff_imposed():
    space = live_space("r984-pause", MODULE_KEYS)
    admin = make_staff(space, username="r984-pause-admin")
    user = make_member(space, username="r984-pause-member")
    membership = MakerspaceMembership.objects.get(user=user, makerspace=space)
    plan = MembershipPlan.objects.create(makerspace=space, name="Monthly", interval="custom_days", custom_days=30,
                                         amount=Decimal("10.00"), currency="usd", auto_renew=True, renewal_open_days=14)
    create_term(admin, membership, plan, starts_at=timezone.now() - timedelta(days=5), price=plan.amount)
    staff_url = reverse("admin-membership-pause", kwargs={"makerspace_id": space.pk, "pk": membership.pk})
    resume_on = (timezone.now() + timedelta(days=20)).date().isoformat()
    started = authenticated_client(admin).post(staff_url, {"resume_on": resume_on, "reason": "Unpaid tool damage"},
                                               format="json")
    assert started.status_code == 201 and started.data["requested_by_member"] is False
    reply = authenticated_client(user).delete(reverse("member-membership-pause", kwargs={"makerspace_id": space.pk}))
    assert reply.status_code == 403  # staff-imposed: only staff lift it (self-service is a member's own pause)
