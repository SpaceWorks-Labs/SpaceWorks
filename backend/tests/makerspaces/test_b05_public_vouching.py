"""The public admission read says whether members can vouch, for the space or any live plan (backend-B05-r3 F2)."""
import pytest
from django.utils import timezone

from apps.makerspaces.models import MembershipPlan
from apps.makerspaces.views_admission import public_admission_payload
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _setup

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_vouch_plan_in_an_approval_space_offers_vouching_until_it_is_archived():
    makerspace, _, _, plan, _ = _setup("approval")
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="vouch")
    features_on(makerspace, "vouching")
    payload = public_admission_payload(makerspace)
    assert payload["vouching"] is True and payload["join_mode"] == "approval"
    MembershipPlan.objects.filter(pk=plan.pk).update(archived_at=timezone.now())
    assert public_admission_payload(makerspace)["vouching"] is False


def test_the_default_plan_says_which_rule_applies_to_someone_who_picks_no_plan():
    makerspace, _, _, plan, _ = _setup("approval")
    assert public_admission_payload(makerspace)["default_plan"]["join_mode"] == "approval"
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="invite_only")
    payload = public_admission_payload(makerspace)
    assert payload["default_plan"]["join_mode"] == "invite_only" and payload["join_mode"] == "approval"
