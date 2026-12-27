"""A charge raised while the plan was open still buys the membership after it closes (decision 2298)."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit import services as audit
from apps.makerspaces.membership_admission import approve_request, request_membership
from apps.makerspaces.membership_plan_promise import deadline, promise_holds
from apps.makerspaces.serializers_admission import AdmissionRequestSerializer
from apps.makerspaces.models import MakerspaceMembership, MakerspaceMembershipSettings, MembershipPlan, MembershipRequest
from apps.payments.checkout_subject import PaymentPlanClosed, cancelled_pending_payment_ids, require_payable_subject
from apps.payments.models import Payment
from apps.payments.models_billing import MakerspaceBillingSettings
from apps.payments.reconciliation import mark_offline
from tests.makerspaces.test_membership_admission_matrix import _setup
from tests.makerspaces.test_membership_j1 import member_role
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def _charged_then_closed(terms=0):
    """A charge made by the real approval path; `terms` is the space's billing setting (0 = its default)."""
    makerspace, manager, applicant, plan, _ = _setup("approval", paid=True, timing="before_activation")
    if terms:
        MakerspaceBillingSettings.objects.update_or_create(makerspace=makerspace, defaults={"payment_terms_days": terms})
    request_membership(applicant, makerspace)
    row = MembershipRequest.objects.get(makerspace=makerspace, user=applicant)
    approve_request(manager, row, member_role(makerspace))
    MembershipPlan.objects.filter(pk=plan.pk).update(join_mode="closed")
    row.refresh_from_db()
    return makerspace, applicant, row


def _later(monkeypatch, **delta):
    then = timezone.now() + timedelta(**delta)
    monkeypatch.setattr(timezone, "now", lambda: then)


def _pay(row):
    manager = MakerspaceMembership.staff_tracks.get(makerspace=row.makerspace, user__username="manager").user
    mark_offline(Payment.objects.get(pk=row.admission_payment_id), manager, settlement=settlement_details())


@pytest.mark.parametrize("terms,day,joins", [(0, 0, True), (0, 13, True), (0, 15, False), (7, 10, True),
                                             (20, 20, True), (20, 21, False)])
def test_the_promise_lasts_the_later_of_fourteen_days_and_the_due_day(monkeypatch, terms, day, joins):
    makerspace, applicant, row = _charged_then_closed(terms)
    _later(monkeypatch, days=day, minutes=1)
    if joins:
        _pay(row)
    else:  # the desk refuses before any money is recorded
        with pytest.raises(PaymentPlanClosed):
            _pay(row)
    assert MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant, status="active").exists() is joins


def test_a_lapsed_charge_is_not_payable_until_the_plan_reopens(monkeypatch):
    _, _, row = _charged_then_closed()
    payment = Payment.objects.get(pk=row.admission_payment_id)
    _later(monkeypatch, days=15)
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


def test_a_desk_entry_is_judged_by_the_received_date_not_by_when_it_is_recorded(monkeypatch):
    makerspace, applicant, row = _charged_then_closed()
    received = timezone.now()
    _later(monkeypatch, days=20)
    manager = MakerspaceMembership.staff_tracks.get(makerspace=makerspace, user__username="manager").user
    payment = Payment.objects.get(pk=row.admission_payment_id)
    with pytest.raises(PaymentPlanClosed):
        mark_offline(payment, manager, settlement=settlement_details())
    mark_offline(payment, manager, settlement={**settlement_details(), "received_at": received})
    assert MakerspaceMembership.objects.filter(makerspace=makerspace, user=applicant, status="active").exists()


def test_an_online_payment_counts_at_the_providers_time(monkeypatch):
    _, _, row = _charged_then_closed()
    made = int(timezone.now().timestamp())
    _later(monkeypatch, days=20)
    payment = Payment.objects.get(pk=row.admission_payment_id)
    audit.record(None, "payment.paid_online", makerspace=row.makerspace, target=payment, meta={"paid_at": made})
    Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_ONLINE)
    payment.refresh_from_db()
    assert promise_holds(row, payment)


def test_the_applicant_is_shown_the_date_and_the_application_lasts_that_long(monkeypatch):
    makerspace, _, row = _charged_then_closed(terms=60)
    shown = AdmissionRequestSerializer(row).data["pay_by"]
    assert shown is not None
    assert row.expires_at >= deadline(row.admission_payment)


def test_a_closed_space_takes_no_money():
    makerspace, _, row = _charged_then_closed()
    MembershipPlan.objects.filter(pk=row.selected_plan_id).update(join_mode="")
    MakerspaceMembershipSettings.objects.filter(makerspace=makerspace).update(join_mode="closed", configured=True)
    payment = Payment.objects.get(pk=row.admission_payment_id)
    with pytest.raises(PaymentPlanClosed):
        require_payable_subject(payment)
    with pytest.raises(PaymentPlanClosed):
        _pay(row)
    assert AdmissionRequestSerializer(row).data["space_closed"] is True


def test_staff_see_who_has_not_paid_and_may_cancel_those_charges(monkeypatch):
    _, _, row = _charged_then_closed()
    plan = row.selected_plan
    sent = []
    monkeypatch.setattr("apps.makerspaces.membership_admission_notifications.notify_admission",
                        lambda target, event: sent.append((target.pk, event)))
    manager = MakerspaceMembership.staff_tracks.get(makerspace=row.makerspace, user__username="manager").user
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


def test_closing_a_plan_tells_who_can_still_pay_once(monkeypatch):
    """Decision 2314: the applicant hears the date when the plan closes, not on a later edit of the closed plan."""
    _, _, row = _charged_then_closed()
    MembershipPlan.objects.filter(pk=row.selected_plan_id).update(join_mode="")
    space = row.makerspace  # changing a plan's join mode is one of the plan rules
    space.enabled_features = sorted(set(space.enabled_features) | {"membership.plan_rules"})
    space.save(update_fields=["enabled_features"])
    sent = []
    monkeypatch.setattr("apps.makerspaces.membership_admission_notifications.notify_admission",
                        lambda target, event: sent.append((target.pk, event)))
    manager = MakerspaceMembership.staff_tracks.get(makerspace=row.makerspace, user__username="manager").user
    client = APIClient()
    client.force_authenticate(manager)
    url = f"/api/v1/admin/membership-plans/{row.selected_plan_id}"
    assert client.patch(url, {"join_mode": "closed"}, format="json").status_code == 200
    assert client.patch(url, {"name": "Still closed"}, format="json").status_code == 200
    assert sent == [(row.pk, "plan_pay_by")]
