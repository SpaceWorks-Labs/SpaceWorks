"""A referral says it activates at once only when the default plan's rule does (backend-B05-r3)."""
import pytest

from apps.makerspaces import membership_services
from apps.makerspaces.models import MembershipPlan
from tests.makerspaces.test_membership_admission_matrix import _setup, _voucher

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("space_mode, plan_mode, auto", [("open", "approval", False), ("approval", "open", True)])
def test_a_referral_follows_the_default_plans_joining_rule(space_mode, plan_mode, auto):
    makerspace, _, _, plan, _ = _setup(space_mode)
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode=plan_mode)
    makerspace.referrals_enabled = True
    makerspace.save(update_fields=["referrals_enabled"])
    referrer, membership = _voucher(makerspace)
    membership.can_refer = True
    membership.save(update_fields=["can_refer"])
    row = membership_services.refer_membership(referrer, makerspace, "b05-referred@example.test")
    assert row.auto_activate_on_claim is auto
