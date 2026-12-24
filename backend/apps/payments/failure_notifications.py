"""A verified failure is an attempt outcome, never a cancellation of the debt."""

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Payment
from apps.payments.notifications import notify_payment


def record_payment_failure(payment, *, event_id, provider, page="", polled_intent="", intent_id=""):
    # Called under the payment lock after the provider event receipt was claimed.
    # A delayed failure must not tell a payer their already settled charge failed.
    if payment.status != Payment.Status.PENDING:
        return payment
    # The poll and the webhook can both see one failed delayed debit; the payer hears it once.
    told = AuditLog.objects.filter(makerspace_id=payment.makerspace_id, target_type="payments.payment",
                                   target_id=str(payment.pk), action="payment.failed")
    if (page and told.filter(meta__page=page).exists()) or (
            intent_id and told.filter(meta__polled_intent=intent_id).exists()):
        return payment
    marks = {key: value for key, value in (("page", page), ("polled_intent", polled_intent)) if value}
    failure = audit.record(None, "payment.failed", makerspace=payment.makerspace, target=payment,
                 meta={"provider": provider, "event_id": event_id, **marks})
    notify_payment(payment, "payment_failed", requester_only=True, occurrence=failure.pk)
    return payment
