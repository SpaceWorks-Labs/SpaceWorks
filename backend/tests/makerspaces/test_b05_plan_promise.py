"""A charge raised while the plan was open still buys the membership after it closes (decision 2298)."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.membership_admission import approve_request, request_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
from apps.payments.checkout_subject import PaymentPlanClosed, cancelled_pending_payment_ids, require_payable_subject
from apps.payments.models import Payment
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def _charged_then_closed():
    makerspace, manager, applicant, plan, _ = _setup("approval", paid=True, timing="before_activation")
    request_membership(applicant, makerspace)
    row = MembershipRequest.objects.get(makerspace=makerspace, user=applicant)
    approve_request(manager, row, member_role(makerspace))
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="closed")
    row.refresh_from_db()
    return makerspace, applicant, row


def _pay(row):
    manager = MakerspaceMembership.objects.get(makerspace=row.makerspace, user__username="manager").user
    mark_offline(Payment.objects.get(pk=row.admission_payment_id), manager, settlement=settlement_details())


@pytest.mark.parametrize("age,due,joins", [(1, None, True), (15, None, False), (30, 1, True), (1, -1, False)])
def test_payment_joins_until_the_due_date_or_fourteen_days(age, due, joins):
    makerspace, applicant, row = _charged_then_closed()
    now = timezone.now()
    Payment.objects.filter(pk=row.admission_payment_id).update(
        created_at=now - timedelta(days=age), due_at=None if due is None else now + timedelta(days=due))
    _pay(row)
    assert MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant, status="active").exists() is joins


def test_a_lapsed_charge_is_not_payable_until_the_plan_reopens():
    makerspace, _, row = _charged_then_closed()
    Payment.objects.filter(pk=row.admission_payment_id).update(due_at=timezone.now() - timedelta(days=1))
    payment = Payment.objects.get(pk=row.admission_payment_id)
    with pytest.raises(PaymentPlanClosed) as refused:
        require_payable_subject(payment)
    assert refused.value.detail["code"] == "membership_plan_closed_unpaid"
    assert cancelled_pending_payment_ids([payment]) == {payment.pk}
    MembershipPlan.objects.filter(pk=row.selected_plan_id).update(join_mode="")
    require_payable_subject(payment)
    assert cancelled_pending_payment_ids([payment]) == set()


def test_a_charge_inside_the_promise_stays_payable():
    _, _, row = _charged_then_closed()
    require_payable_subject(Payment.objects.get(pk=row.admission_payment_id))


def test_staff_see_who_has_not_paid_and_may_cancel_those_charges(monkeypatch):
    _, _, row = _charged_then_closed()
    plan = row.selected_plan
    sent = []
    monkeypatch.setattr("apps.makerspaces.membership_admission_notifications.notify_admission",
                        lambda target, event: sent.append((target.pk, event)))
    manager = MakerspaceMembership.objects.get(makerspace=row.makerspace, user__username="manager").user
    client = APIClient()
    client.force_authenticate(manager)
    url = f"/api/v1/admin/membership-plans/{plan.pk}"
    assert client.patch(url, {"name": plan.name}, format="json").data["unpaid_admissions"] == 1
    response = client.patch(url, {"cancel_unpaid_admissions": True}, format="json")
    assert response.status_code == 200 and response.data["unpaid_admissions"] == 0
    row.refresh_from_db()
    assert row.state == "canceled"
    assert Payment.objects.get(pk=row.admission_payment_id).status == Payment.Status.CANCELED
    assert (row.pk, "plan_closed") in sent
