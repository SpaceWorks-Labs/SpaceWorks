"""Signature checks that turn a hosting provider callback into one plain event."""
import hashlib
import hmac
import json

from .models import HostingInvoiceReceipt, PlatformHostingBillingSettings


class _PaidEvent(dict):
    """The settlement fields, plus the page that was paid."""

    session_id = None


def verify_stripe(payload, signature):
    import stripe

    settings_row = PlatformHostingBillingSettings.current()
    secret = settings_row.secret("stripe_webhook_secret")
    if not secret:
        raise ValueError("No Stripe webhook secret.")
    event = stripe.Webhook.construct_event(payload, signature, secret)
    failed = event["type"] == "checkout.session.async_payment_failed"
    if not failed and event["type"] not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
        return None
    session = event["data"]["object"]
    if hasattr(session, "to_dict"):
        session = session.to_dict()
    invoice_id = (session.get("metadata") or {}).get("hosting_invoice_id")
    if failed:  # the delayed debit of a completed page failed: that page can never be paid
        return {"invoice_id": invoice_id, "failed_session": session["id"]}
    if session.get("payment_status") != "paid":
        return None
    event = _PaidEvent({
        "invoice_id": invoice_id, "amount_minor": session.get("amount_total"),
        "currency": (session.get("currency") or "").upper(),
        "reference": session.get("payment_intent") or session["id"],
        "method": HostingInvoiceReceipt.Method.ONLINE_STRIPE})
    event.session_id = session.get("id")
    return event


def verify_razorpay(payload, signature):
    secret = PlatformHostingBillingSettings.current().secret("razorpay_webhook_secret")
    if not secret or not signature:
        raise ValueError("Missing Razorpay secret or signature.")
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.encode("utf-8", "replace")):
        raise ValueError("Razorpay signature mismatch.")
    body = json.loads(payload.decode() or "{}")
    if body.get("event") != "payment_link.paid":
        return None
    link = ((body.get("payload") or {}).get("payment_link") or {}).get("entity") or {}
    payment = ((body.get("payload") or {}).get("payment") or {}).get("entity") or {}
    event = _PaidEvent({
        "invoice_id": (link.get("notes") or {}).get("hosting_invoice_id"),
        "amount_minor": payment.get("amount"), "currency": (payment.get("currency") or "").upper(),
        "reference": payment.get("id") or link.get("id"), "method": HostingInvoiceReceipt.Method.ONLINE_RAZORPAY})
    event.session_id = link.get("id")  # a paid older link closes the newer one
    return event
