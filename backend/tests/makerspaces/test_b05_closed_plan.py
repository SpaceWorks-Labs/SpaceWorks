"""A closed plan is closed on every path, as a closed space is (decision 2280)."""
import pytest

from apps.makerspaces.membership_activation import _activate_membership
from apps.makerspaces.membership_admission import approve_request, request_membership
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.membership_legacy import invite_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
from apps.makerspaces.walk_in_services import create_walk_in_member
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = pytest.mark.django_db(transaction=True)


def _close(plan):
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="closed")


def _refused(call):
    with pytest.raises(AdmissionError) as refused:
        call()
    assert refused.value.detail["code"] == "membership_plan_closed"
    assert "Someone who manages this makerspace's settings can open it." in str(refused.value.detail["detail"])


@pytest.mark.parametrize("path", ["apply", "direct", "walk_in", "invite"])
def test_a_closed_default_plan_refuses_a_member_manager_too(path):
    makerspace, manager, applicant, plan, _ = _setup("open")
    _close(plan)
    role = member_role(makerspace)
    _refused({
        "apply": lambda: request_membership(applicant, makerspace),
        "direct": lambda: _activate_membership(manager, makerspace, applicant, role, source="staff_create"),
        "walk_in": lambda: create_walk_in_member(manager, makerspace, display_name="Desk walk in"),
        "invite": lambda: invite_membership(manager, makerspace, "b05-closed@example.com", role),
    }[path])
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists()
    assert not MembershipRequest.objects.filter(makerspace=makerspace).exists()


def test_an_application_made_before_the_plan_closed_cannot_be_approved():
    makerspace, manager, applicant, plan, _ = _setup("approval")
    assert request_membership(applicant, makerspace).state == "requested"
    row = MembershipRequest.objects.get(makerspace=makerspace, user=applicant)
    _close(plan)
    _refused(lambda: approve_request(manager, row, member_role(makerspace)))
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists()
