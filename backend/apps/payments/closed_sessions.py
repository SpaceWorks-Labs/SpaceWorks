"""Ask Stripe which hosted pages are closed, before a key change takes any lock.

A key may change only when no old hosted page can still take money. Stripe is asked here with no lock and no
transaction held; each "expired" answer, which is final, is stored in a short transaction of its own. The locked
write (``credential_validation``) then only reads: a page still open, or opened meanwhile, refuses the change.
"""
from django.db import transaction

from apps.payments import stripe_client
from apps.payments.checkout_expiry import forget_closed_checkout
from apps.payments.credential_validation import changed_credentials, open_sessions

PAGES_PER_REQUEST = 20  # answers are stored, so saving again goes on with the next pages


def release(provider, stored, changes, makerspace_id=None):
    """Store what Stripe confirms closed. Stops at the first page that may still be open."""
    from apps.payments.models import Payment
    from apps.payments.resolution import source_for_payment

    if stored is None or not stored.pk or not changed_credentials(stored, changes):
        return
    # The space's form refuses a pending charge whatever Stripe says, so its page is left alone.
    if provider == Payment.StripeProvider.RAW and open_sessions(provider, makerspace_id).filter(
            status=Payment.Status.PENDING).exists():
        return
    for payment in open_sessions(provider, makerspace_id).order_by("pk")[:PAGES_PER_REQUEST]:
        source = source_for_payment(payment)
        if source is None or not stripe_client.checkout_session_is_closed(
                source, payment.stripe_checkout_session_id):
            return
        _store_closed(payment)


@transaction.atomic
def _store_closed(payment):
    from apps.core.lock_order import lock_makerspaces
    from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, permitted

    with permitted({ARCHIVED_SETTLEMENT}):
        lock_makerspaces((payment.makerspace_id,), role="write")
    row = open_sessions(payment.stripe_provider, payment.makerspace_id).select_for_update(of=("self",)).filter(
        pk=payment.pk, stripe_checkout_session_id=payment.stripe_checkout_session_id).first()
    if row is not None:
        row.save(update_fields=[*forget_closed_checkout(row), "updated_at"])
