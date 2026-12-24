"""One definition of "this hosted checkout is dead", shared by every path that learns it.

A hosted checkout is recorded twice on a Payment: the historic Stripe-shaped columns
(`stripe_checkout_session_id`, `stripe_checkout_url`) and the provider-agnostic ones
(`external_order_id`, `checkout_url`) added for the provider seam. The expiry webhook and
credential rotation used to clear only the Stripe pair, so the generic `checkout_url` kept
the expired link and `create_checkout_url` handed it back on every retry: once a session
expired, the member could never be given a working link again.
"""

from django.utils import timezone

#: Every column that names a live hosted page, plus the stamp that marks it closed.
CLOSED_CHECKOUT_FIELDS = [
    "stripe_checkout_session_expired_at",
    "stripe_checkout_session_id",
    "stripe_checkout_url",
    "external_order_id",
    "checkout_url",
]


def forget_closed_checkout(payment):
    """Clear a hosted page the provider has confirmed closed. Returns the fields to save.

    Never touches `status`, `amount` or `stripe_payment_intent_id`: the intent is what a
    refund of a settled charge is sent against, so it outlives the page that created it.
    """
    payment.stripe_checkout_session_expired_at = timezone.now()
    payment.stripe_checkout_session_id = None
    payment.stripe_checkout_url = ""
    payment.external_order_id = None
    payment.checkout_url = ""
    return list(CLOSED_CHECKOUT_FIELDS)


def release_failed_checkout(payment, session_id, intent_id):
    """A completed page whose delayed debit failed can never be paid: forget it, once, so the
    member gets a new one. The intent is kept so a late success of that page still settles."""
    if payment.status != payment.Status.PENDING or payment.stripe_checkout_session_id != session_id:
        return
    fields = forget_closed_checkout(payment)
    if intent_id:
        payment.stripe_payment_intent_id = intent_id
        fields.append("stripe_payment_intent_id")
    payment.save(update_fields=[*fields, "updated_at"])


def release_polled_failure(payment_id, session_id, intent_id):
    """The poll's half of the failed delayed debit: release the page and tell the payer once."""
    from django.db import transaction

    from apps.core.lock_order import lock_audited_rows
    from apps.payments.failure_notifications import record_payment_failure
    from apps.payments.models import Payment

    with transaction.atomic():
        rows = Payment.objects.select_related("makerspace").filter(pk=payment_id)
        payment = lock_audited_rows(rows, role="write", of=("self",)).get()
        if payment.status != payment.Status.PENDING or payment.stripe_checkout_session_id != session_id:
            return False  # settled, or a newer page replaced the one that was asked about
        release_failed_checkout(payment, session_id, intent_id)
        record_payment_failure(payment, event_id=f"poll:{payment.pk}:{intent_id}", provider="stripe",
                               page=session_id, polled_intent=intent_id)
    return True


def live_checkout_url(payment):
    """The hosted link a member may still pay, from whichever rail raised it, or ""."""
    if payment.status != payment.Status.PENDING or payment.stripe_checkout_session_expired_at:
        return ""
    return payment.checkout_url or payment.stripe_checkout_url or ""
