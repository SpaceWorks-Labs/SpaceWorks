"""D07-R11 (593(1), 733, 448): invitation-request decline/invite and membership-term cancel refuse by standing.

Both resolved their row through `scope_by_action(MANAGE_MEMBERS)` first, so a staff member WITH standing in the space
but WITHOUT `manage_members` (a Booking Manager) was told 404 "No MembershipTerm matches the given query" - the same
words a foreign or missing id gets. Now: standing without the action is 403 `permission_denied`, a Membership-off space
is still the 404 `SurfaceOff` first (448), and an actor with no standing keeps the uniform 404. Nothing changes state.
"""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.makerspaces.models import InvitationRequest, MakerspaceMembership, MembershipPlan, MembershipTerm
from tests.fixed_roles.helpers import staff_account
from tests.makerspaces.test_membership_j1 import member_role, space, user
from tests.module_helpers import disable_module
from tests.return_helpers import authenticated_client

pytestmark = pytest.mark.django_db


@pytest.fixture
def world():
    home, away = space("d07r11-members"), space("d07r11-members-away")
    home.enabled_modules = sorted({*home.enabled_modules, "membership"})  # opt-in module: switch it on explicitly
    home.save(update_fields=["enabled_modules"])
    row = MakerspaceMembership.objects.create(
        makerspace=home, user=user("d07r11-member"), assigned_role=member_role(home), role="custom")
    plan = MembershipPlan.objects.create(makerspace=home, name="Monthly", interval="monthly", amount="10")
    now = timezone.now()
    term = MembershipTerm.objects.create(membership=row, plan=plan, starts_at=now, ends_at=now + timedelta(days=30))
    invitation = InvitationRequest.objects.create(makerspace=home, name="Visitor", email="visitor@example.test")
    return home, away, term, invitation


def _calls(term, invitation):
    return (("admin-membership-term-cancel", term.pk, {}), ("admin-invitation-request-decline", invitation.pk, {}))


def _post(user_, name, pk, body):
    return authenticated_client(user_).post(reverse(name, args=[pk]), body, format="json")


def _unchanged(term, invitation):
    term.refresh_from_db(); invitation.refresh_from_db()
    assert term.status == "active" and invitation.status == "pending"


def test_standing_staff_without_manage_members_gets_403(world):
    home, _away, term, invitation = world
    booker = staff_account(home, "d07r11-booker", "booking_manager")
    for name, pk, body in _calls(term, invitation):
        response = _post(booker, name, pk, body)
        assert response.status_code == 403, (name, response.content)
    _unchanged(term, invitation)


def test_no_standing_keeps_the_uniform_404(world):
    _home, away, term, invitation = world
    stranger = staff_account(away, "d07r11-stranger", "space_manager")
    for name, pk, body in _calls(term, invitation):
        assert _post(stranger, name, pk, body).status_code == 404, name
        assert _post(stranger, name, 10**9, body).status_code == 404, name
    _unchanged(term, invitation)


def test_membership_off_answers_the_surface_404_before_the_403(world):
    home, _away, term, invitation = world
    booker = staff_account(home, "d07r11-booker-off", "booking_manager")
    disable_module(home, "membership")
    for name, pk, body in _calls(term, invitation):
        response = _post(booker, name, pk, body)
        assert response.status_code == 404 and "membership" in str(response.data), (name, response.content)
    _unchanged(term, invitation)
