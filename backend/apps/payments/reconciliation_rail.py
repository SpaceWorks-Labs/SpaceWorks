"""Closing a live online rail when staff settle a charge another way.

Split out of `reconciliation.py` at the 300-line ceiling.
"""

import logging

from django.utils import timezone

from apps.payments import stripe_client
from apps.payments.models import Payment
from apps.payments.resolution import source_for_payment

logger = logging.getLogger(__name__)


def _expire_checkout_best_effort(payment, *, require_remote_close=False):
    """Close a live online rail when staff settle a charge another way.

    Without this a member can still pay a hosted link or confirm a native PaymentIntent
    for a charge already marked offline or waived. Reconciliation can proceed even
    if the vendor refuses. Quote expiry instead requires the provider to confirm
    closure before the charge can be cancelled.
    """
    if (
        payment.provider == Payment.Provider.RAZORPAY
        and payment.online_rail == Payment.OnlineRail.NATIVE_PAYMENT_INTENT
    ):
        if require_remote_close and payment.external_order_id:
            return False
        # Orders have no cancellation API. Mark closed locally, retain the order for
        # late-capture matching, and let webhook settlement correct/flag real money.
        if payment.external_order_id and not payment.stripe_checkout_session_expired_at:
            payment.stripe_checkout_session_expired_at = timezone.now()
        return True
    if (
        payment.stripe_payment_intent_id
        and (payment.online_rail == Payment.OnlineRail.NATIVE_PAYMENT_INTENT
             or (require_remote_close and not (payment.external_order_id or payment.stripe_checkout_session_id)))
    ):
        try:
            source = source_for_payment(payment)
            if source is None:
                raise stripe_client.PaymentsUnavailable(
                    "The payment's provider credentials are no longer configured."
                )
            if stripe_client.cancel_payment_intent(
                source, payment.stripe_payment_intent_id
            ):
                return True
            logger.warning(
                "payment_intent_cancellation_unconfirmed",
                extra={"payment_id": payment.pk},
            )
        except Exception:
            logger.exception(
                "payment_intent_cancellation_failed",
                extra={"payment_id": payment.pk},
            )
        return False

    order_id = payment.external_order_id or payment.stripe_checkout_session_id
    if not order_id:
        return not require_remote_close or not (payment.checkout_url or payment.stripe_checkout_url)
    if payment.stripe_checkout_session_expired_at and (not require_remote_close or payment.provider == Payment.Provider.STRIPE):
        return True
    try:
        source = source_for_payment(payment)
        if source is None:
            raise stripe_client.PaymentsUnavailable(
                "The payment's provider credentials are no longer configured."
            )
        if payment.provider != payment.Provider.STRIPE:
            from apps.payments.providers import get_provider

            closed = get_provider(payment.provider).expire_checkout(source, order_id) is True
            # Stamped either way for reconciliation: the row turns terminal and keeps its
            # order id, so a late capture of a link that stayed open is still matched.
            payment.stripe_checkout_session_expired_at = timezone.now()
            return closed
        if stripe_client.expire_checkout_session(source, order_id):
            payment.stripe_checkout_session_expired_at = timezone.now()
            return True
    except Exception:
        logger.exception(
            "payment_checkout_expiry_failed", extra={"payment_id": payment.pk}
        )
    return False
