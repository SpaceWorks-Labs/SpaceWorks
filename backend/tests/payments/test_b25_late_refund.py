"""backend-B25-r3 F2: a refund that arrives after it was released is booked, and a second one is flagged."""
from decimal import Decimal
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationEnvelope
from apps.payments.models import Payment, Refund
from apps.payments.services_refund_webhooks import apply_razorpay_refund_event, apply_stripe_refund_event
from tests.payments.test_refunds import paid_deposit, stripe_space

pytestmark = pytest.mark.django_db


def _event(payment, refund, status="succeeded"):
    return {"id": f"evt_{status}", "type": "refund.updated", "data": {"object": {
        "id": "re_late", "payment_intent": "pi_late", "status": status, "amount": int(refund.amount * 100),
        "metadata": {"refund_id": str(refund.pk), "payment_id": str(payment.pk)}}}}


@pytest.mark.parametrize(("sent", "second", "booked"), [(True, False, True), (True, True, True), (False, False, False)])
def test_a_released_refund_that_arrives_is_booked(monkeypatch, sent, second, booked):
    space, actor = stripe_space(f"b25-late-{sent}-{second}".lower(), monkeypatch, [])
    payment = paid_deposit(space, actor, intent="pi_late")
    refund = Refund.objects.create(
        payment=payment, amount=payment.amount, currency=payment.currency, provider="stripe", created_by=actor,
        dispatch_requested=True, status="failed", settled_at=timezone.now(),
        last_sent_at=timezone.now() if sent else None)  # never sent: the provider refused it outright
    if second:
        Refund.objects.create(payment=payment, amount=Decimal(payment.amount), currency=payment.currency,
                              provider="stripe", created_by=actor, status="succeeded", external_refund_id="re_2")

    apply_stripe_refund_event(space, _event(payment, refund), provider=payment.stripe_provider)

    refund.refresh_from_db()
    assert refund.status == ("succeeded" if booked else "failed")
    assert AuditLog.objects.filter(action="payment.refund_duplicate").exists() == second
    told = NotificationEnvelope.objects.filter(event="refund_needs_check", context__duplicate=True)
    before = told.count()
    assert bool(before) == second  # finance staff hear of a double payment, and only of one
    apply_stripe_refund_event(space, _event(payment, refund), provider=payment.stripe_provider)  # redelivered
    assert told.count() == before


@pytest.mark.parametrize(("name", "status", "booked"), [("refund.processed", "processed", True),
                                                        ("refund.created", "pending", False)])
def test_a_released_razorpay_refund_is_booked_only_once_processed(monkeypatch, name, status, booked):
    space, actor = stripe_space(f"b25-late-rzp-{status}", monkeypatch, [])
    payment = paid_deposit(space, actor, intent="pi_rzp", provider="razorpay")
    Payment.objects.filter(pk=payment.pk).update(external_payment_id="pay_late")
    refund = Refund.objects.create(payment=payment, amount=payment.amount, currency=payment.currency,
                                   provider="razorpay", created_by=actor, dispatch_requested=True,
                                   status="failed", settled_at=timezone.now(), last_sent_at=timezone.now())
    event = SimpleNamespace(event_id=f"evt_{name}", event_type=name, refund_id="rfnd_1", payment_id="pay_late",
                            refund_status="succeeded" if status == "processed" else status,
                            refund_amount_minor=int(refund.amount * 100),
                            refund_metadata={"refund_id": str(refund.pk), "payment_id": str(payment.pk)})

    apply_razorpay_refund_event(space, event)

    refund.refresh_from_db()
    assert refund.status == ("succeeded" if booked else "failed")


@pytest.mark.parametrize(("again", "flagged"), [("40.00", 1), ("10.00", 0)])
def test_the_same_amount_sent_again_is_flagged_below_the_charge(monkeypatch, again, flagged):
    space, actor = stripe_space(f"b25-late-again-{flagged}", monkeypatch, [])
    payment = paid_deposit(space, actor, intent="pi_late", amount="100.00")
    refund = Refund.objects.create(payment=payment, amount=Decimal("40.00"), currency=payment.currency,
                                   provider="stripe", created_by=actor, dispatch_requested=True, status="failed",
                                   settled_at=timezone.now(), last_sent_at=timezone.now())
    Refund.objects.create(payment=payment, amount=Decimal(again), currency=payment.currency, provider="stripe",
                          created_by=actor, status="succeeded", external_refund_id="re_2")

    apply_stripe_refund_event(space, _event(payment, refund), provider=payment.stripe_provider)

    assert AuditLog.objects.filter(action="payment.refund_duplicate").count() == flagged
