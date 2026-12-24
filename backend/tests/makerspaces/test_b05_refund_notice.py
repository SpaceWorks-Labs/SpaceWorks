"""Money for a closed plan that bought no membership is explained to the applicant (backend-B05-r5 F2)."""
from datetime import timedelta

import pytest
from django.utils import timezone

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
    manager = MakerspaceMembership.objects.get(makerspace=row.makerspace, user__username="manager").user
    mark_offline(Payment.objects.get(pk=row.admission_payment_id), manager, settlement=settlement_details())


def test_a_payment_after_the_time_has_passed_tells_the_applicant_it_will_be_refunded(monkeypatch):
    makerspace, _, row = _charged_then_closed()
    Payment.objects.filter(pk=row.admission_payment_id).update(due_at=timezone.now() - timedelta(days=1))
    sent = []
    monkeypatch.setattr("apps.makerspaces.membership_admission_notifications.notify_admission",
                        lambda target, event: sent.append((target.pk, event)))
    _pay(row)
    row.refresh_from_db()
    assert row.state == "canceled"
    assert sent == [(row.pk, "refund_due")]
    assert AdmissionRequestSerializer(row).data["refund_from"] == makerspace.name
