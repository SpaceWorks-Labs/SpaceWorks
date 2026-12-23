"""The plan's own joining rule decides whether vouches are enough (backend-B05-r2 F2)."""
import pytest

from apps.makerspaces.membership_admission_settings import AdmissionError
from apps.makerspaces.membership_vouching import vouch_for_request
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _application, _setup, _voucher

pytestmark = pytest.mark.django_db(transaction=True)


def test_vouches_do_not_admit_an_applicant_whose_plan_needs_staff_approval():
    makerspace, _, applicant, plan, _ = _setup("vouch", vouches_required=1, vouch_replaces_approval=True)
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="approval")
    row = _application(makerspace, applicant)
    voucher, _ = _voucher(makerspace)
    with pytest.raises(AdmissionError) as refused:
        vouch_for_request(voucher, row)
    assert refused.value.detail["code"] == "membership_vouching_disabled"
    row.refresh_from_db()
    assert row.state == "requested" and row.approved_at is None
    assert not MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant).exists()


def test_a_vouch_plan_in_an_approval_space_collects_vouches():
    makerspace, _, applicant, plan, _ = _setup("approval", vouches_required=1)
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="vouch")
    features_on(makerspace, "vouching")
    row = _application(makerspace, applicant)
    assert row.state == "awaiting_vouches"
    voucher, _ = _voucher(makerspace)
    vouch_for_request(voucher, row)
    row.refresh_from_db()
    assert row.state == "requested" and row.vouches.count() == 1
