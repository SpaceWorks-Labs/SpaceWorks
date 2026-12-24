"""A verified failure is an attempt outcome, never a cancellation of the debt."""

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Payment
from apps.payments.notifications import notify_payment


def record_payment_failure(payment, *, event_id, provider, page="", debit_intent=""):
    """`page`: the hosted page a failed delayed debit came from (its webhook or the poll).
    `debit_intent`: the intent of a failed delayed debit, from either kind of report."""
    # Called under the payment lock after the provider event receipt was claimed.
    # A delayed failure must not tell a payer their already settled charge failed.
    if payment.status != Payment.Status.PENDING or _already_told(payment, page, debit_intent):
        return payment
    marks = {key: value for key, value in (("page", page), ("debit_intent", debit_intent)) if value}
    failure = audit.record(None, "payment.failed", makerspace=payment.makerspace, target=payment,
                 meta={"provider": provider, "event_id": event_id, **marks})
    notify_payment(payment, "payment_failed", requester_only=True, occurrence=failure.pk)
    return payment


def _already_told(payment, page, debit_intent):
    """One failed debit is reported by the page's event, the intent's event and the poll, in any
    order; the payer hears it once. Two intent events stay two attempts (a native retry)."""
    told = AuditLog.objects.filter(makerspace_id=payment.makerspace_id, target_type="payments.payment",
                                   target_id=str(payment.pk), action="payment.failed")
    if page:
        return told.filter(meta__page=page).exists() or bool(
            debit_intent and told.filter(meta__debit_intent=debit_intent).exists())
    return bool(debit_intent) and told.filter(meta__debit_intent=debit_intent, meta__has_key="page").exists()
