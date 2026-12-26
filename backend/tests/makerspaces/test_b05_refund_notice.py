"""Money for a closed plan that bought no membership is explained to the applicant (backend-B05-r5 F2)."""
import pytest

from apps.accounts.models import User
from apps.integrations.notification_catalog import FEATURE_EVENTS, F
from apps.makerspaces.membership_admission_payments import close_admission
from apps.payments.models import RefundCase
from apps.payments.refund_policy import area_for
from apps.makerspaces.membership_admission import approve_request, request_membership
from apps.makerspaces.models import MakerspaceMembership, MembershipPlan, MembershipRequest
from apps.makerspaces.serializers_admission import AdmissionRequestSerializer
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
    manager = MakerspaceMembership.staff_tracks.get(makerspace=row.makerspace, user__username="manager").user
    mark_offline(Payment.objects.get(pk=row.admission_payment_id), manager, settlement=settlement_details())


def test_a_payment_that_buys_no_membership_tells_the_applicant_it_will_be_refunded(monkeypatch):
    makerspace, applicant, row = _charged_then_closed()
    User.objects.filter(pk=applicant.pk).update(access_status="restricted")
    sent = []
    monkeypatch.setattr("apps.makerspaces.membership_admission_notifications.notify_admission",
                        lambda target, event: sent.append((target.pk, event)))
    _pay(row)
    row.refresh_from_db()
    assert row.state == "canceled"
    assert sent == [(row.pk, "refund_due")]
    assert AdmissionRequestSerializer(row).data["refund_from"] == makerspace.name


def test_a_late_capture_on_a_cancelled_charge_still_names_who_refunds():
    makerspace, applicant, row = _charged_then_closed()
    close_admission(None, row)
    payment = Payment.objects.get(pk=row.admission_payment_id)
    assert payment.status == Payment.Status.CANCELED
    assert AdmissionRequestSerializer(row).data["refund_from"] is None
    # The case a late capture opens (`capture_flags._case_for_cancelled_capture`): the charge stays cancelled.
    RefundCase.objects.create(payment=payment, area=area_for(payment), due_amount=payment.amount,
                              separate_capture=True, kind=RefundCase.Kind.DUE,
                              reason_code=RefundCase.ReasonCode.CAPTURE_FLAGGED, policy_snapshot={})
    row = MembershipRequest.objects.get(pk=row.pk)
    assert AdmissionRequestSerializer(row).data["refund_from"] == makerspace.name


def test_the_notice_events_are_declared():
    for event in ("plan_closed", "plan_pay_by", "refund_due"):
        assert event in FEATURE_EVENTS[F.MEMBERS]
