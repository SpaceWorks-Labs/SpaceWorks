from decimal import Decimal

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import Payment, PaymentCaptureFlag, Refund
from apps.payments.refund_policy import capture_payment_key
from apps.payments.services import apply_connect_webhook_event, apply_webhook_event
from tests.payments.test_refunds import paid_deposit, stripe_space

pytestmark = pytest.mark.django_db


def _refund_event(event_id, intent, refund_id, *, status, account=None):
    return {
        "id": event_id,
        "account": account,
        "type": "refund.updated",
        "data": {"object": {"id": refund_id, "payment_intent": intent, "amount": 300, "status": status}},
    }


def test_connect_routes_refund_for_separate_capture_only_to_its_own_account(monkeypatch):
    space, staff = stripe_space("connect-separate-capture", monkeypatch, [])
    payment = paid_deposit(space, staff, intent="pi_original")
    Payment.objects.filter(pk=payment.pk).update(
        stripe_provider=Payment.StripeProvider.CONNECT, stripe_connected_account_id="acct_merchant",
    )
    PaymentCaptureFlag.objects.create(
        makerspace=space, payment=payment, kind=PaymentCaptureFlag.Kind.DUPLICATE, provider=Payment.Provider.STRIPE,
        provider_payment_id="pi_separate", captured_minor=300, captured_currency="usd", captured_amount=Decimal("3.00"),
        prior_status=Payment.Status.PAID_ONLINE, resolution=PaymentCaptureFlag.Resolution.REFUND_CASE,
        resolved_at=timezone.now(), resolved_by=staff,
    )
    refund = Refund.objects.create(
        payment=payment, amount=Decimal("3.00"), currency="usd", provider=Payment.Provider.STRIPE,
        created_by=staff, capture_payment_key=capture_payment_key("pi_separate"),
    )

    foreign = _refund_event("evt_foreign", "pi_separate", "re_separate", status="failed", account="acct_other")
    assert apply_connect_webhook_event(foreign) is None
    refund.refresh_from_db()
    assert refund.status == Refund.Status.PENDING

    own = _refund_event("evt_own", "pi_separate", "re_separate", status="failed", account="acct_merchant")
    assert [row.pk for row in apply_connect_webhook_event(own)] == [refund.pk]
    refund.refresh_from_db()
    assert (refund.status, refund.external_refund_id) == (Refund.Status.FAILED, "re_separate")


def test_distinct_pending_events_record_provider_acceptance_once(monkeypatch):
    space, staff = stripe_space("pending-refund-events", monkeypatch, [])
    payment = paid_deposit(space, staff)
    refund = Refund.objects.create(
        payment=payment, amount=Decimal("3.00"), currency="usd", provider=Payment.Provider.STRIPE, created_by=staff,
    )

    for event_id in ("evt_pending_first", "evt_pending_second"):
        event = _refund_event(event_id, "pi_1", "re_pending", status="pending")
        assert [row.pk for row in apply_webhook_event(space, event)] == [refund.pk]

    refund.refresh_from_db()
    assert (refund.status, refund.external_refund_id) == (Refund.Status.PENDING, "re_pending")
    assert AuditLog.objects.filter(makerspace=space, action="payment.refund_requested", meta__refund_id=refund.pk).count() == 1
