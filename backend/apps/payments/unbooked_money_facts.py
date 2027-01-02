"""What money a verified provider event reports, if any: provider ids and amounts only, never a person."""

import hashlib
from dataclasses import dataclass

from django.db.models import Q

from apps.payments.models import Payment
from apps.payments.provider_values import provider_value as _value


@dataclass(frozen=True)
class Money:
    provider: str
    kind: str  # "paid", "refunded" or "disputed"
    event_id: str
    reference: str
    amount_minor: int
    currency: str
    metadata: object
    handles: Q
    sibling: bool = False  # a second report of money another event books
    once: str = ""
    intent: str = ""  # a refund or dispute names its PaymentIntent, not the ids we put on it
    account: str = ""  # the connected account that sent it


def _capture(provider, capture_id):
    from apps.payments.services_refund_webhooks import _capture_match
    return _capture_match(provider, capture_id)


def stripe_money(event):
    event_id, event_type = _value(event, "id"), _value(event, "type") or ""
    obj = _value(_value(event, "data") or {}, "object") or {}
    intent = _value(obj, "payment_intent")
    handles, sibling, reference = Q(), False, intent
    if (event_type == "checkout.session.completed" and _value(obj, "payment_status") == "paid") \
            or event_type == "checkout.session.async_payment_succeeded":
        kind, amount = "paid", _value(obj, "amount_total")
        session = _value(obj, "id")
        handles = Q(stripe_checkout_session_id=session)
        if intent:
            handles |= Q(stripe_payment_intent_id=intent)
        reference = intent or session
    elif event_type == "payment_intent.succeeded":
        kind, amount, sibling = "paid", _value(obj, "amount_received") or _value(obj, "amount"), True
        reference = _value(obj, "id")
        handles = Q(stripe_payment_intent_id=reference)
    elif event_type in {"charge.refunded", "charge.refund.updated", "refund.created", "refund.updated"}:
        if _value(obj, "status") in {"failed", "canceled"} and event_type != "charge.refunded":
            return None
        kind = "refunded"
        amount = _value(obj, "amount_refunded" if event_type == "charge.refunded" else "amount")
    elif event_type.startswith("charge.dispute."):
        kind, amount = "disputed", _value(obj, "amount")
    else:
        return None
    if kind != "paid" and intent:
        handles = Q(stripe_payment_intent_id=intent) | _capture(Payment.Provider.STRIPE, intent)
    if not event_id or not reference:
        return None
    return Money(Payment.Provider.STRIPE, kind, event_id, str(reference), int(amount or 0),
                 str(_value(obj, "currency") or ""), _value(obj, "metadata") or {}, handles, sibling, event_id,
                 str(intent or ""), str(_value(event, "account") or ""))


def razorpay_money(event):
    handles = Q()
    if event.order_id:
        handles |= Q(external_order_id=event.order_id)
    if event.payment_id:
        handles |= Q(external_payment_id=event.payment_id) | _capture(Payment.Provider.RAZORPAY, event.payment_id)
    metadata, amount, sibling = event.metadata, event.amount_minor, False
    if event.refund_id:
        if event.refund_status == "failed":
            return None
        kind, reference, amount = "refunded", event.refund_id, event.refund_amount_minor
        metadata = {**(event.metadata or {}), **(event.refund_metadata or {})}
    elif event.dispute_id:
        kind, reference, amount = "disputed", event.dispute_id, event.dispute_amount_minor
    elif event.is_paid:
        kind, reference = "paid", event.payment_id or event.order_id
        sibling = event.event_type != "payment_link.paid"
    else:
        return None
    if not event.event_id or not reference:
        return None
    # The delivery id is outside the signature, so a replayed body is one report (claim_razorpay_event).
    digest = getattr(event, "body_sha256", "")
    once = "sha256:" + digest if digest else hashlib.sha256(event.event_id.encode()).hexdigest()
    return Money(Payment.Provider.RAZORPAY, kind, event.event_id, reference, int(amount or 0),
                 event.currency, metadata, handles, sibling, once)
