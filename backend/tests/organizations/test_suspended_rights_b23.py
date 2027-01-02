"""Decision 2250: an organization the platform has not approved pauses the staff rights held through it."""

import pytest

from apps.accounts import rbac
from apps.organizations.models import Organization

from .test_org_authority import grant, link, make_makerspace, make_organization, make_user

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("standing", ["pending_review", "changes_requested", "suspended"])
def test_rights_held_through_an_unapproved_organization_are_paused_and_come_back(standing):
    user = make_user("paused-actor")
    space = make_makerspace("paused-space")
    organization = make_organization("paused-org")
    link(organization, space, "manager")
    membership = grant(organization, user, [rbac.Action.MANAGE_EVENTS])
    assert rbac.can(user, rbac.Action.MANAGE_EVENTS, space.pk)

    Organization.objects.filter(pk=organization.pk).update(review_status=standing)
    membership.refresh_from_db()

    assert rbac.effective_actions(user, space.pk) == set()
    assert rbac.actions_for_organization_membership(membership) == set()
    assert not rbac.can(user, rbac.Action.MANAGE_EVENTS, space.pk)
    assert space.pk not in rbac.makerspaces_for_action(user, rbac.Action.MANAGE_EVENTS)
    membership.refresh_from_db()
    assert membership.status == "active"  # the membership and its data rights are untouched

    Organization.objects.filter(pk=organization.pk).update(review_status="approved")
    assert rbac.can(user, rbac.Action.MANAGE_EVENTS, space.pk)
