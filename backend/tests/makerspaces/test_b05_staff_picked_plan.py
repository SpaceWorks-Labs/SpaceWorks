"""Staff approval checks the plan staff picked, before anything is charged (backend-B05-r4 F1)."""
from decimal import Decimal

import pytest

from apps.makerspaces.membership_admission import approve_request, request_membership
from apps.makerspaces.membership_admission_bulk import bulk_decide
from apps.makerspaces.membership_admission_settings import AdmissionError, settings_for
from apps.makerspaces.membership_join_order import approve_automatically
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
from apps.payments.models import Payment
from tests.makerspaces.l4_helpers import features_on
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role

pytestmark = pytest.mark.django_db(transaction=True)


def _applied(paid=True):
    makerspace, manager, applicant, plan, _ = _setup("approval", paid=paid, timing="before_activation")
    request_membership(applicant, makerspace)
    row = MembershipRequest.objects.get(makerspace=makerspace, user=applicant)
    return makerspace, manager, applicant, plan, row


def _plan(makerspace, name, join_mode="", amount="20.00"):
    return MembershipPlan.objects.create(makerspace=makerspace, name=name, interval="monthly",
                                         amount=Decimal(amount), currency="usd", join_mode=join_mode)


def _close(plan):
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="closed")


def _untouched(row, plan):
    row.refresh_from_db()
    assert (row.state, row.approved_at, row.selected_plan_id, row.admission_payment_id) == ("requested", None, plan.pk, None)
    assert not Payment.objects.filter(makerspace=row.makerspace).exists()


def test_a_closed_plan_picked_by_staff_is_refused_before_any_charge():
    makerspace, manager, _, plan, row = _applied()
    closed = _plan(makerspace, "Closed", "closed")
    with pytest.raises(AdmissionError) as refused:
        approve_request(manager, row, member_role(makerspace), plan=closed)
    assert refused.value.detail["code"] == "membership_plan_closed"
    _untouched(row, plan)


def test_staff_may_move_an_applicant_off_a_closed_plan_onto_an_open_one():
    makerspace, manager, applicant, plan, row = _applied(paid=False)
    other = _plan(makerspace, "Open", amount="0.00")
    _close(plan)
    approve_request(manager, row, member_role(makerspace), plan=other)
    assert MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant, status="active").exists()


def test_bulk_approval_refuses_an_applicant_whose_plan_closed_and_charges_nothing():
    makerspace, manager, _, plan, row = _applied()
    features_on(makerspace, "admission_tools")
    _close(plan)
    [result] = bulk_decide(manager, makerspace, [row.pk], decision="approve", role=member_role(makerspace))
    assert (result["ok"], result["code"]) == (False, "membership_plan_closed")
    _untouched(row, plan)


def test_automatic_approval_leaves_a_closed_plan_for_staff_without_charging():
    makerspace, _, _, plan, row = _applied()
    _close(plan)
    row.refresh_from_db()
    assert approve_automatically(row, settings_for(makerspace), ["open"]) is None
    _untouched(row, plan)
