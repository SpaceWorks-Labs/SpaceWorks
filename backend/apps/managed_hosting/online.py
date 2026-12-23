"""Payer-opened Stripe and Razorpay checkout for hosting invoices, with signed settlement."""

from django.utils.translation import gettext
import hashlib
import hmac
import json
import logging
import time

import requests
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows
from apps.payments.provider_values import provider_dict
from apps.space_controls.errors import SpaceControlConflict
from apps.space_controls.write_policy import ARCHIVED_SETTLEMENT, BOTH, permitted
from apps.tenant_migration.gate_errors import SourceMigrationGateError

from .availability import public_base_url, require_online_billing
from .billing import restore_checkout_marker
from .models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings
from .online_unapplied import flag_unapplied

logger = logging.getLogger(__name__)
TIMEOUT = 15
PENDING = "pending:"
PENDING_TTL = 120  # seconds; a crashed starter's marker is taken over after this


class ProviderUnavailable(SpaceControlConflict):
    def __init__(self, detail="Online payment is not configured for hosting invoices."):
        super().__init__("online_billing_unavailable", detail)


def _marker_live(handle):
    try:
        return handle.startswith(PENDING) and time.time() - float(handle[len(PENDING):]) < PENDING_TTL
    except ValueError:
        return False


def _claim(makerspace_id, invoice_id, provider, *, replacing=None):
    with transaction.atomic():
        invoice = lock_audited_rows(
            HostingInvoice.objects.filter(pk=invoice_id, makerspace_id=makerspace_id), role="write").get()
        if invoice.status != HostingInvoice.Status.OPEN:
            raise SpaceControlConflict("invoice_not_open", gettext("This invoice is not open."))
        handle = invoice.provider_session_id
        if _marker_live(handle):
            raise SpaceControlConflict("checkout_in_progress", gettext("A checkout for this invoice is already starting."))
        if replacing is None and handle and not handle.startswith(PENDING) and invoice.provider == provider:
            return invoice, handle, None, None
        if replacing is not None and handle != replacing:
            raise SpaceControlConflict("checkout_in_progress", gettext("A checkout for this invoice is already starting."))
        stale = (invoice.provider, handle) if handle and not handle.startswith(PENDING) and replacing is None else None
        marker = f"{PENDING}{time.time():.3f}"
        HostingInvoice.objects.filter(pk=invoice.pk).update(provider_session_id=marker)
        return invoice, None, marker, stale


def start_checkout(makerspace_id, invoice_id, *, actor=None):
    """One live provider session per invoice: an existing still-open one is returned, never a second (a member
    must not be able to pay twice). The provider is only called with the invoice unlocked."""
    require_online_billing()
    settings_row = PlatformHostingBillingSettings.load()
    if settings_row.provider == "stripe" and settings_row.stripe_secret_key:
        provider, live, create = "stripe", _stripe_live, _stripe_session
    elif settings_row.provider == "razorpay" and settings_row.razorpay_key_id and settings_row.razorpay_key_secret:
        provider, live, create = "razorpay", _razorpay_live, _razorpay_link
    else:
        raise ProviderUnavailable()
    invoice, handle, marker, stale = _claim(makerspace_id, invoice_id, provider)
    if stale:
        try:
            (_stripe_live if stale[0] == "stripe" else _razorpay_live)(settings_row, stale[1], invoice)
        except SpaceControlConflict as exc:
            # Keep the old handle when its payment is unsettled or its state is unknown.
            restored = restore_checkout_marker(invoice, marker, stale[1])
            if not restored and not HostingInvoice.objects.filter(pk=invoice.pk, status=HostingInvoice.Status.OPEN).exists():
                from .billing import close_checkout
                close_checkout(invoice, *stale, actor, settings_row=settings_row)
            logger.warning("hosting_checkout_switch_refused", extra={
                "invoice_id": invoice.pk, "provider": stale[0], "error_class": type(exc).__name__})
            raise
        (_stripe_close if stale[0] == "stripe" else _razorpay_close)(settings_row, stale[1])
    if handle:
        url = live(settings_row, handle, invoice)
        if url:
            return url
        invoice, _, marker, _stale = _claim(makerspace_id, invoice_id, provider, replacing=handle)
        (_stripe_close if provider == "stripe" else _razorpay_close)(settings_row, handle)
    try:
        back = f"{public_base_url()}/m/{invoice.makerspace.slug}/admin/usage?invoice={invoice.pk}"
        session_id, url = create(settings_row, invoice, back)
    except Exception:
        restore_checkout_marker(invoice, marker)
        raise
    try:
        with transaction.atomic():
            rows = HostingInvoice.objects.filter(pk=invoice.pk, makerspace_id=invoice.makerspace_id)
            current = lock_audited_rows(rows, role="write").get()
            if current.status != HostingInvoice.Status.OPEN:
                raise SpaceControlConflict("invoice_not_open", gettext("This invoice is not open."))
            if current.provider_session_id != marker:
                raise SpaceControlConflict("checkout_in_progress", gettext("A checkout for this invoice is already starting."))
            HostingInvoice.objects.filter(pk=invoice.pk).update(provider=provider, provider_session_id=session_id)
            audit.record(actor, "managed_hosting.invoice_checkout_started", makerspace=invoice.makerspace, target=invoice,
                         meta={"provider": provider})
    except (SourceMigrationGateError, NotFound):
        # Leave the expiring marker in place and close the unpublished session without a tenant write.
        (_stripe_close if provider == "stripe" else _razorpay_close)(settings_row, session_id)
        raise
    except (SpaceControlConflict, HostingInvoice.DoesNotExist):
        from .billing import close_checkout
        restore_checkout_marker(invoice, marker)
        close_checkout(invoice, provider, session_id, actor, settings_row=settings_row)
        raise
    return url


def _differs(amount, currency, invoice):
    """True when the provider reports an amount/currency other than the invoice's (absent values are not a mismatch)."""
    return (amount is not None and amount != invoice.amount_minor) or (
        bool(currency) and str(currency).upper() != invoice.currency.upper())


def _stripe_live(settings_row, handle, invoice):
    """The still-open session's URL; None when it expired; a paid-but-unsettled one blocks a second."""
    import stripe

    try:
        session = provider_dict(stripe.checkout.Session.retrieve(handle, api_key=settings_row.secret("stripe_secret_key")))
        state, url = session["status"], session.get("url")
        amount, currency = session.get("amount_total"), session.get("currency")
    except Exception as exc:
        logger.warning("hosting_checkout_failed", extra={"provider": "stripe", "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    if state == "complete":
        raise SpaceControlConflict("checkout_completing", gettext("A payment for this invoice just went through; it will show as paid shortly."))
    if _differs(amount, currency, invoice):
        return None  # priced for an older amount/currency: never reuse it
    return url if state == "open" and isinstance(url, str) and url else None


def _razorpay_live(settings_row, handle, invoice):
    try:
        response = requests.get(f"https://api.razorpay.com/v1/payment_links/{handle}", timeout=TIMEOUT,
                                auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret")))
        response.raise_for_status()
        body = response.json()
        state, url = body["status"], body.get("short_url")
        amount, currency = body.get("amount"), body.get("currency")
    except Exception as exc:
        logger.warning("hosting_checkout_failed", extra={"provider": "razorpay", "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    if state in ("paid", "partially_paid"):
        raise SpaceControlConflict("checkout_completing", gettext("A payment for this invoice just went through; it will show as paid shortly."))
    if _differs(amount, currency, invoice):
        return None
    return url if state == "created" and isinstance(url, str) and url else None


def _stripe_close(settings_row, handle):
    """Best-effort: expire a superseded Checkout Session. A failure is logged and never blocks the new one."""
    try:
        import stripe
        stripe.checkout.Session.expire(handle, api_key=settings_row.secret("stripe_secret_key"))
    except Exception as exc:
        logger.warning("hosting_checkout_close_failed", extra={"provider": "stripe", "error_class": type(exc).__name__})
        return False
    return True


def _razorpay_close(settings_row, handle):
    """Best-effort: cancel a superseded payment link. A failure is logged and never blocks the new one."""
    try:
        requests.post(f"https://api.razorpay.com/v1/payment_links/{handle}/cancel", timeout=TIMEOUT,
                      auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret"))).raise_for_status()
    except Exception as exc:
        logger.warning("hosting_checkout_close_failed", extra={"provider": "razorpay", "error_class": type(exc).__name__})
        return False
    return True


def _stripe_session(settings_row, invoice, back):
    import stripe

    try:
        session = stripe.checkout.Session.create(
            api_key=settings_row.secret("stripe_secret_key"), mode="payment",
            line_items=[{"quantity": 1, "price_data": {
                "currency": invoice.currency.lower(), "unit_amount": invoice.amount_minor,
                "product_data": {"name": f"Space Works hosting {invoice.number}"}}}],
            success_url=back + "&paid=1", cancel_url=back,
            client_reference_id=str(invoice.pk), metadata={"hosting_invoice_id": str(invoice.pk)},
        )
        session_id, url = session["id"], session["url"]
        if not isinstance(session_id, str) or not session_id or not isinstance(url, str) or not url:
            raise ValueError("Invalid checkout session.")
    except Exception as exc:  # provider text may carry account details: log the type only
        logger.warning("hosting_checkout_failed", extra={"provider": "stripe", "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    return session_id, url


def _razorpay_link(settings_row, invoice, back):
    try:
        response = requests.post(
            "https://api.razorpay.com/v1/payment_links", timeout=TIMEOUT,
            auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret")),
            json={"amount": invoice.amount_minor, "currency": invoice.currency, "reference_id": invoice.number,
                  "description": f"Space Works hosting {invoice.number}", "callback_url": back,
                  "callback_method": "get", "notes": {"hosting_invoice_id": str(invoice.pk)}})
        response.raise_for_status()
        body = response.json()
    except Exception as exc:
        logger.warning("hosting_checkout_failed", extra={"provider": "razorpay", "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    return body["id"], body["short_url"]


def verify_stripe(payload, signature):
    import stripe

    settings_row = PlatformHostingBillingSettings.load()
    secret = settings_row.secret("stripe_webhook_secret")
    if not secret:
        raise ValueError("No Stripe webhook secret.")
    event = stripe.Webhook.construct_event(payload, signature, secret)
    if event["type"] not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):  # or paid later
        return None
    session = event["data"]["object"]
    if hasattr(session, "to_dict"):
        session = session.to_dict()
    if session.get("payment_status") != "paid":
        return None
    return {"invoice_id": (session.get("metadata") or {}).get("hosting_invoice_id"),
            "amount_minor": session.get("amount_total"), "currency": (session.get("currency") or "").upper(),
            "reference": session.get("payment_intent") or session["id"], "method": HostingInvoiceReceipt.Method.ONLINE_STRIPE}


def verify_razorpay(payload, signature):
    secret = PlatformHostingBillingSettings.load().secret("razorpay_webhook_secret")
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
    return {"invoice_id": (link.get("notes") or {}).get("hosting_invoice_id"),
            "amount_minor": payment.get("amount"), "currency": (payment.get("currency") or "").upper(),
            "reference": payment.get("id") or link.get("id"), "method": HostingInvoiceReceipt.Method.ONLINE_RAZORPAY}


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def settle(event):
    """Apply one verified paid event; returns True when this call settled the invoice."""
    from .billing import _settle
    if not event or not str(event.get("invoice_id") or "").isdigit():
        return False
    with transaction.atomic():
        invoice = lock_audited_rows(HostingInvoice.objects.filter(pk=int(event["invoice_id"])), role="write", for_pii=True).first()
        if invoice is None or invoice.status != HostingInvoice.Status.OPEN:
            return invoice is not None and flag_unapplied(invoice, event)  # FLOW-MONEY: money for a closed invoice
        if event["amount_minor"] != invoice.amount_minor or event["currency"] != invoice.currency:
            logger.warning("hosting_payment_mismatch", extra={"hosting_invoice_id": invoice.pk})
            _flag_mismatch(invoice, event)
            return False
        try:
            with transaction.atomic():
                _settle(invoice, method=event["method"], reference=str(event["reference"]),
                        received_on=timezone.localdate(), amount_minor=invoice.amount_minor, note="", actor=None)
        except IntegrityError:
            return False
    return True


def _flag_mismatch(invoice, event):
    """A provider charged an amount/currency other than the invoice's: the invoice stays open and unpaid, and an
    audit entry (once per provider reference, so webhook retries do not repeat it) tells staff to reconcile it by
    hand. Hosting invoices have no ledger row of their own, so this entry is the reconciliation record."""
    from apps.audit.models import AuditLog

    reference = str(event.get("reference") or "")[:200]
    if AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch", target_id=str(invoice.pk),
                               meta__reference=reference).exists():
        return
    audit.record(None, "managed_hosting.invoice_payment_mismatch", makerspace=invoice.makerspace, target=invoice,
                 meta={"method": event.get("method"), "reference": reference,
                       "paid_amount_minor": event.get("amount_minor"), "paid_currency": event.get("currency"),
                       "invoice_amount_minor": invoice.amount_minor, "invoice_currency": invoice.currency})
    from .mismatch_notice import notify_superadmins
    notify_superadmins(invoice, reference)  # only reached on the first sighting of this reference
