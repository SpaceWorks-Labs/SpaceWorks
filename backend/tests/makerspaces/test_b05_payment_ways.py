"""Every way to pay, before and after the deadline: money committed in time joins, whenever it reaches us."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.makerspaces.membership_admission_payments import sweep_admissions
from apps.makerspaces.membership_plan_promise import deadline
from apps.makerspaces.models import MakerspaceMembership, MembershipRequest
from apps.payments import gateway_poll
from apps.payments.checkout_subject import PaymentPlanClosed
from apps.payments.debits import record_started
from apps.payments.models import Payment
from apps.payments.offline_claims import confirm_claim, reject_claim, submit_claim
from apps.payments.providers.base import WebhookEvent
from apps.payments.reconciliation import mark_offline
from apps.payments.services_webhooks import apply_razorpay_webhook_event, apply_webhook_event
from apps.payments_rail.provider_poll import PolledCapture
from tests.makerspaces.test_b05_plan_promise import _charged_then_closed
from tests.return_helpers import settlement_details

pytestmark = pytest.mark.django_db(transaction=True)


def _stripe_page(payment, event_id, kind, status, at):
    return {"id": event_id, "type": kind, "created": int(at.timestamp()),
            "data": {"object": {"id": "cs_b05", "payment_status": status, "payment_intent": "pi_b05"}}}


def _rail(payment, provider):
    ids = ({"stripe_provider": "raw", "stripe_checkout_session_id": "cs_b05"} if provider == "stripe"
           else {"external_order_id": "order_b05"})
    Payment.objects.filter(pk=payment.pk).update(provider=provider, **ids)


def _card(space, payment, at):
    _rail(payment, "stripe")
    return lambda: apply_webhook_event(space, _stripe_page(payment, "evt_c", "checkout.session.completed", "paid", at))


def _bank_debit(space, payment, at):
    _rail(payment, "stripe")
    apply_webhook_event(space, _stripe_page(payment, "evt_s", "checkout.session.completed", "unpaid", at))
    return lambda: apply_webhook_event(space, _stripe_page(
        payment, "evt_d", "checkout.session.async_payment_succeeded", "paid", timezone.now()))


def _polled_debit(space, payment, at):
    _rail(payment, "stripe")
    record_started(payment.pk, payment.makerspace_id, int(at.timestamp()))
    return lambda: gateway_poll._settle(payment.pk, PolledCapture(
        True, "pi_b05", paid_at=int(timezone.now().timestamp())))


def _poll(space, payment, at):
    _rail(payment, "stripe")
    return lambda: gateway_poll._settle(payment.pk, PolledCapture(True, "pi_b05", paid_at=int(at.timestamp())))


def _late_webhook(space, payment, at):
    _rail(payment, "razorpay")
    return lambda: apply_razorpay_webhook_event(space, WebhookEvent(
        event_id="evt_r", is_paid=True, order_id="order_b05", payment_id="pay_b05", occurred_at=int(at.timestamp())))


def _desk(space, payment, at):
    manager = MakerspaceMembership.staff_tracks.get(makerspace=space, user__username="manager").user
    return lambda: mark_offline(Payment.objects.get(pk=payment.pk), manager,
                                settlement={**settlement_details(), "received_at": at})


@pytest.mark.parametrize("offset", [timedelta(hours=-1), timedelta(0), timedelta(hours=1)])  # at = too late
@pytest.mark.parametrize("way", [_card, _bank_debit, _polled_debit, _poll, _late_webhook, _desk])
def test_money_committed_before_the_deadline_joins(monkeypatch, way, offset):
    space, applicant, row = _charged_then_closed()
    payment = Payment.objects.get(pk=row.admission_payment_id)
    end = deadline(payment)
    in_time = offset < timedelta(0)
    arrive = way(space, payment, end + offset)
    debit = way in (_bank_debit, _polled_debit)
    # A debit is waited for however long; other money has a week past the deadline to be recorded.
    later = end + timedelta(days=30 if debit else 6)
    MembershipRequest.objects.filter(pk=row.pk).update(expires_at=end)  # due for the sweep in that week
    monkeypatch.setattr(timezone, "now", lambda: later)
    sweep_admissions(now=later)
    assert MembershipRequest.objects.get(pk=row.pk).state == "awaiting_payment", "not cancelled under the payer"
    if way is _desk and not in_time:
        with pytest.raises(PaymentPlanClosed):
            arrive()
    else:
        arrive()
    joined = MakerspaceMembership.objects.filter(makerspace=space, user=applicant, status="active").exists()
    assert joined is in_time


def test_after_the_week_an_unpaid_application_is_cancelled(monkeypatch):
    _, _, row = _charged_then_closed()
    end = deadline(Payment.objects.get(pk=row.admission_payment_id))
    MembershipRequest.objects.filter(pk=row.pk).update(expires_at=end)
    sweep_admissions(now=end + timedelta(days=7, seconds=1))
    assert MembershipRequest.objects.get(pk=row.pk).state == "expired"


@pytest.mark.parametrize("decision", ["confirm", "reject"])
def test_an_i_paid_claim_keeps_the_application_until_staff_decide(monkeypatch, decision):
    space, applicant, row = _charged_then_closed()
    payment = Payment.objects.get(pk=row.admission_payment_id)
    manager = MakerspaceMembership.staff_tracks.get(makerspace=space, user__username="manager").user
    end = deadline(payment)
    claim = submit_claim(payment, claimant=applicant, reference="UTR-B05-1", paid_on=timezone.localdate())
    later = end + timedelta(days=60)
    MembershipRequest.objects.filter(pk=row.pk).update(expires_at=end)
    monkeypatch.setattr(timezone, "now", lambda: later)
    sweep_admissions(now=later)
    assert MembershipRequest.objects.get(pk=row.pk).state == "awaiting_payment"
    if decision == "confirm":
        confirm_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
        assert MakerspaceMembership.objects.filter(makerspace=space, user=applicant, status="active").exists()
    else:
        reject_claim(actor=manager, makerspace_id=space.pk, claim_id=claim.pk)
        sweep_admissions(now=later)
        assert MembershipRequest.objects.get(pk=row.pk).state == "expired"
