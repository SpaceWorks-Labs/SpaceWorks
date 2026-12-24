"""An open of the payment in the app restarts the week the gateway poll follows it for."""
from apps.audit import services as audit


def record_app_open(payment, *, actor, audited=True):
    """Under the caller's Payment lock. `audited` is False when the caller just audited creating it."""
    if payment.stripe_checkout_session_expired_at is not None:
        payment.stripe_checkout_session_expired_at = None
        payment.save(update_fields=["stripe_checkout_session_expired_at", "updated_at"])
    if audited:
        audit.record(actor, "payment.mobile_checkout_opened", makerspace=payment.makerspace, target=payment)
