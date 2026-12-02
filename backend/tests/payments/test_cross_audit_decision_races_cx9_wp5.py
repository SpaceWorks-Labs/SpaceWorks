"""Two independent connections must not spend the same refund or creator slot twice."""
from decimal import Decimal

import pytest
from django.db import connection
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.payments.donations.models import DonationCampaign
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.services_refund_cases import request_refund
from apps.payments.services_refund_decisions import approve_case, decline_case
from tests.limits_0120.creator_races_cx7 import race_creators
from tests.makerspaces.test_daily_delivery_creator_races_cx7 import race
from tests.modules.switch_matrix_object_helpers import client_for
from tests.payments.ledger_fixtures_cx11b_g5 import refund_receipt, seed, settled

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_payments_ledger]


@pytest.mark.parametrize("other_decision", ["approve", "decline"])
def test_concurrent_case_decisions_commit_exactly_one_decision_and_at_most_one_refund(other_decision):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    s = seed(False)
    settled(s)
    case = request_refund(s.payment, member=s.payer, reason="WP5 decision race")
    def decide(index):
        row = RefundCase.objects.get(pk=case.pk)
        if index == 1 and other_decision == "decline":
            return decline_case(row, actor=s.actor, note="WP5 concurrent decline")
        return approve_case(row, actor=s.actor, amount=Decimal("25"), receipt=refund_receipt(), keep_membership=True)
    assert race_creators(decide) == [(201, "created"), (409, "refund_case_closed")]
    case.refresh_from_db()
    # Either thread may acquire the Payment -> RefundCase locks first. Each
    # possible winner has an independently exact row, money and audit outcome.
    if case.status == "approved":
        assert (case.approved_amount, Refund.objects.filter(payment=s.payment).count()) == (Decimal("25"), 1)
        refund = Refund.objects.get(pk=case.refund_id)
        assert (refund.amount, refund.status, refund.provider) == (Decimal("25"), "succeeded", "manual")
        assert AuditLog.objects.filter(makerspace=s.space, action="payment.refund_case_approved").count() == 1
        assert AuditLog.objects.filter(makerspace=s.space, action="payment.refund_case_declined").count() == 0
    else:
        assert (case.status, case.refund_id, Refund.objects.filter(payment=s.payment).count()) == ("declined", None, 0)
        assert AuditLog.objects.filter(makerspace=s.space, action="payment.refund_case_declined").count() == 1
        assert AuditLog.objects.filter(makerspace=s.space, action="payment.refund_case_approved").count() == 0
    assert Payment.objects.get(pk=s.payment.pk).status == "paid_offline"


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_campaign_create_and_restore_contend_for_the_same_last_slot(native):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    s = seed(native)
    archived = DonationCampaign.objects.create(makerspace=s.space, name="Archived", slug="archived",
        currency="inr", created_by=s.actor, is_active=False)
    s.space.resource_limit_overrides = {"donation_campaigns": 1}
    s.space.save(update_fields=["resource_limit_overrides"])
    clients = [s.client, client_for(s.actor, s.space, native)]
    create_url = reverse("admin-donation-campaigns", kwargs={"makerspace_id": s.space.pk})
    restore_url = reverse("admin-donation-campaign", kwargs={"makerspace_id": s.space.pk, "pk": archived.pk})
    def write(index):
        if index == 0:
            return clients[0].post(create_url, {"name": "New fund", "slug": "new-fund"}, format="json")
        return clients[1].patch(restore_url, {"is_active": True}, format="json")
    created, restored = race(write)
    if created.status_code == 201:
        assert (restored.status_code, restored.json()["code"]) == (409, "donation_campaigns_quota_reached")
        assert list(DonationCampaign.objects.filter(makerspace=s.space, is_active=True).values_list("slug", flat=True)) == ["new-fund"]
        assert DonationCampaign.objects.get(pk=archived.pk).is_active is False
        assert AuditLog.objects.filter(makerspace=s.space, action="donation.campaign_created").count() == 1
        assert AuditLog.objects.filter(makerspace=s.space, action="donation.campaign_updated").count() == 0
    else:
        assert (created.status_code, created.json()["code"]) == (409, "donation_campaigns_quota_reached")
        assert restored.status_code == 200
        assert list(DonationCampaign.objects.filter(makerspace=s.space, is_active=True).values_list("pk", flat=True)) == [archived.pk]
        assert DonationCampaign.objects.filter(makerspace=s.space).count() == 1
        assert AuditLog.objects.filter(makerspace=s.space, action="donation.campaign_created").count() == 0
        assert AuditLog.objects.filter(makerspace=s.space, action="donation.campaign_updated").count() == 1
