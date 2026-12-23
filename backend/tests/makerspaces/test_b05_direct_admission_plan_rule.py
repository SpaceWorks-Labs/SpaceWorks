"""Direct staff admission and walk-ins follow the default plan's joining rule (backend-B05-r3 F4)."""
import pytest
from rest_framework.exceptions import PermissionDenied

from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.accounts.account_factories import make_staff
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = pytest.mark.django_db(transaction=True)


def test_direct_staff_admission_on_a_vouch_plan_needs_an_application():
    makerspace, manager, applicant, plan, _ = _setup("approval", vouches_required=1)
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="vouch")
    features_on(makerspace, "vouching")
    with pytest.raises(AdmissionError) as refused:
        _activate_membership(manager, makerspace, applicant, member_role(makerspace), source="staff_create")
    assert refused.value.detail["code"] == "membership_application_required"
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists()


def test_the_desk_cannot_add_a_walk_in_to_an_invite_only_default_plan():
    makerspace, _, _, plan, _ = _setup("approval")
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="invite_only")
    desk = make_staff(makerspace, username="b05-invite-desk", role_slug="handover")
    with pytest.raises(PermissionDenied):
        create_walk_in_member(desk, makerspace, display_name="Desk walk in")
