"""A walk-in and a vouch notice follow the plan's joining rule (backend-B05-r3 F3)."""
from types import SimpleNamespace

import pytest

from apps.makerspaces.membership_vouching import vouch_for_request
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
from apps.makerspaces.notifications_p2_vouches import eligible
from apps.makerspaces.walk_in_services import create_walk_in_member
from apps.operations.notifications_p2 import revision
from tests.accounts.account_factories import make_staff
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _application, _setup, _voucher

pytestmark = pytest.mark.django_db(transaction=True)


def _walk_ins(space_mode, plan_mode):
    makerspace, manager, _, plan, _ = _setup(space_mode, vouches_required=1)
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode=plan_mode)
    features_on(makerspace, "vouching")
    desk = make_staff(makerspace, username="b05-walk-in-desk", role_slug="handover")
    return (create_walk_in_member(desk, makerspace, display_name="Desk walk in"),
            create_walk_in_member(manager, makerspace, display_name="Manager walk in"))


def test_walk_ins_on_a_vouch_plan_in_an_approval_space_wait_for_vouches():
    for row in _walk_ins("approval", "vouch"):
        assert isinstance(row, MembershipRequest) and row.state == "awaiting_vouches"
        assert not MakerspaceMembership.objects.filter(makerspace=row.makerspace, user=row.user).exists()


def test_walk_ins_on_an_approval_plan_in_a_vouch_space_are_decided_by_staff():
    waiting, admitted = _walk_ins("vouch", "approval")
    assert isinstance(waiting, MembershipRequest) and waiting.state == "requested"
    assert isinstance(admitted, MakerspaceMembership) and admitted.status == "active"


def test_the_vouch_notice_of_a_vouch_plan_in_an_approval_space_is_sent():
    makerspace, _, applicant, plan, _ = _setup("approval", vouches_required=1)
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="vouch")
    features_on(makerspace, "vouching")
    row = _application(makerspace, applicant)
    voucher, _ = _voucher(makerspace)
    vouch_for_request(voucher, row)
    vouch = row.vouches.get()
    for audience, recipient in (("staff", None), ("requester", applicant.pk)):
        assert eligible(SimpleNamespace(
            makerspace_id=makerspace.pk, source_id=vouch.pk, event="vouched", audience=audience,
            recipient_id=recipient, revision=revision(vouch.pk, vouch.created_at)))
