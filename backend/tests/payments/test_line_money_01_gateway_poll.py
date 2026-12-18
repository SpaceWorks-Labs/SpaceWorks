import pytest
from django.utils import timezone

from apps.payments import gateway_poll
from apps.payments.models import Payment, Refund
from tests.l5_local.helpers import dues, setup

pytestmark = pytest.mark.django_db


def test_open_attempt_batch_rotates_past_the_oldest_still_pending_attempt(monkeypatch):
    space, _, payer = setup("line-money-open-poll")
    first = dues(space, payer, external_order_id="cs_line_money_first")
    second = dues(space, payer, external_order_id="cs_line_money_second")
    monkeypatch.setattr(gateway_poll, "BATCH", 1)

    assert list(gateway_poll._open_attempts(space)) == [first]
    assert list(gateway_poll._open_attempts(space)) == [second]
    assert list(gateway_poll._open_attempts(space)) == [first]


def test_refund_batch_rotates_past_the_oldest_unresolved_refund(monkeypatch):
    space, manager, payer = setup("line-money-refund-poll")
    now = timezone.now()
    payment = dues(space, payer, status=Payment.Status.PAID_ONLINE, stripe_payment_intent_id="pi_line_money")
    first = Refund.objects.create(payment=payment, amount="10.00", currency=payment.currency,
                                  created_by=manager, provider="stripe", external_refund_id="re_line_money_first")
    second = Refund.objects.create(payment=payment, amount="10.00", currency=payment.currency,
                                   created_by=manager, provider="stripe", external_refund_id="re_line_money_second")
    monkeypatch.setattr(gateway_poll, "BATCH", 1)

    assert list(gateway_poll._pending_refunds(space, now)) == [first]
    assert list(gateway_poll._pending_refunds(space, now)) == [second]
    assert list(gateway_poll._pending_refunds(space, now)) == [first]
