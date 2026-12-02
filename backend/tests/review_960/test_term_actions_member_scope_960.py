"""REVIEW-960 F5: term cancel and the new approve-renewal act ON a member but never apply the unit/grouping
member scope (decision 963 says every act on a member is scoped: 404 out of scope)."""
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from django.urls import reverse

from apps.makerspaces.membership_plan_services import create_term
from apps.makerspaces.models import MembershipPlan
from tests.groupings.test_groupings_scope import World
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


def _outside_term(world, **plan_extra):
    world.scope_lead(world.north)
    plan = MembershipPlan.objects.create(makerspace=world.space, name="Monthly", interval="custom_days", custom_days=30,
                                         amount=Decimal("0"), currency="usd", **plan_extra)
    return create_term(world.admin, world.members["kochi_novice"], plan,
                       starts_at=datetime(2026, 10, 21, 12, tzinfo=UTC), price=Decimal("0"))


def test_scoped_lead_cannot_approve_the_renewal_of_an_out_of_scope_member():
    world = World()
    term = _outside_term(world, renewal_requires_approval=True)
    response = authenticated_client(world.lead).post(reverse("admin-membership-term-approve-renewal", args=[term.pk]))
    assert response.status_code == 404, response.content


def test_scoped_lead_cannot_cancel_the_term_of_an_out_of_scope_member():
    world = World()
    term = _outside_term(world)
    response = authenticated_client(world.lead).post(reverse("admin-membership-term-cancel", args=[term.pk]))
    assert response.status_code == 404, response.content
