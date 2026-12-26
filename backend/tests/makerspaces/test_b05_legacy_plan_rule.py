"""Where admission was never configured, a plan's joining rule still applies (decision 2280(c))."""
import pytest

from apps.makerspaces.membership_admission import request_membership
from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.models import Makerspace, MakerspaceMembership, MembershipPlan, MembershipRequest
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_j1 import space, user

pytestmark = pytest.mark.django_db(transaction=True)


def _listed(policy, join_mode):
    makerspace = space(f"b05-legacy-{policy}-{join_mode or 'none'}", membership_policy=policy)
    features_on(makerspace, "public_plans")
    makerspace.enabled_modules = sorted({*(makerspace.enabled_modules or []), "membership"})
    makerspace.save(update_fields=["enabled_modules"])
    plan = MembershipPlan.objects.create(makerspace=makerspace, name="Listed", amount=0, currency="usd",
                                         interval="monthly", is_public=True, join_mode=join_mode)
    return makerspace, plan, user(f"b05-legacy-{policy}-{join_mode or 'none'}")


@pytest.mark.parametrize("policy,join_mode,outcome", [
    ("open", "approval", "requested"),
    ("request", "open", "joined"),
    ("invite_only", "open", "joined"),
    ("request", None, "requested"),
])
def test_the_chosen_plans_mode_decides_on_the_old_path(policy, join_mode, outcome):
    makerspace, plan, applicant = _listed(policy, join_mode or "")
    result = request_membership(applicant, makerspace, plan_id=plan.pk)
    assert result["outcome"] == outcome
    assert MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists() is (outcome == "joined")


@pytest.mark.parametrize("join_mode,code", [("closed", "membership_plan_closed"),
                                            ("invite_only", "membership_invite_required")])
def test_a_closed_or_invite_only_plan_refuses_on_the_old_path(join_mode, code):
    makerspace, plan, applicant = _listed("open", join_mode)
    with pytest.raises(AdmissionError) as refused:
        request_membership(applicant, makerspace, plan_id=plan.pk)
    assert refused.value.detail["code"] == code
    assert not MembershipRequest.objects.filter(makerspace=makerspace).exists()
