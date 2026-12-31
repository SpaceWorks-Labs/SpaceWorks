"""Payer-opened Stripe and Razorpay checkout for hosting invoices, with signed settlement."""

from django.utils.translation import gettext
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
from .online_lookup import OPEN_PAGE, PAID, InvoicePaid, clear_unclosed, read_page, settle_found, stripe_api
from .online_lookup import PENDING as PENDING_PAGE
from .online_release import release_failed_checkout
from .online_unapplied import flag_unapplied
from .unclosed_pages import close_or_keep
from .online_verify import verify_razorpay, verify_stripe  # noqa: F401  (re-exported)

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
    # No page without a webhook secret (decision 2274): the provider could never report the payment.
    if not settings_row.checkout_ready():
        raise ProviderUnavailable()
    if settings_row.provider == "stripe":
        provider, live, create = "stripe", _stripe_live, _stripe_session
    else:
        provider, live, create = "razorpay", _razorpay_live, _razorpay_link
    row = HostingInvoice.objects.filter(pk=invoice_id, makerspace_id=makerspace_id,
                                        status=HostingInvoice.Status.OPEN).first()
    if row is not None:
        clear_unclosed(settings_row, row)
    invoice, handle, marker, stale = _claim(makerspace_id, invoice_id, provider)
    if stale:
        try:
            (_stripe_live if stale[0] == "stripe" else _razorpay_live)(settings_row, stale[1], invoice)
        except InvoicePaid:
            raise
        except SpaceControlConflict as exc:
            # Keep the old handle when its payment is unsettled or its state is unknown.
            restored = restore_checkout_marker(invoice, marker, stale[1])
            if not restored and not HostingInvoice.objects.filter(pk=invoice.pk, status=HostingInvoice.Status.OPEN).exists():
                from .billing import close_checkout
                close_checkout(invoice, *stale, actor, settings_row=settings_row)
            logger.warning("hosting_checkout_switch_refused", extra={
                "invoice_id": invoice.pk, "provider": stale[0], "error_class": type(exc).__name__})
            raise
        close_or_keep(settings_row, invoice, stale[0], stale[1])
    if handle:
        url = live(settings_row, handle, invoice)
        if url:
            return url
        invoice, _, marker, _stale = _claim(makerspace_id, invoice_id, provider, replacing=handle)
        close_or_keep(settings_row, invoice, provider, handle)
    invoice.checkout_marker = marker  # names this one attempt to the provider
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
    return _live(settings_row, "stripe", handle, invoice)


def _razorpay_live(settings_row, handle, invoice):
    return _live(settings_row, "razorpay", handle, invoice)


def _live(settings_row, provider, handle, invoice):
    """The still-open page's URL; None when it expired; a paid one is settled; a paying one blocks a second."""
    try:
        page = read_page(settings_row, provider, handle, invoice)
    except Exception as exc:
        logger.warning("hosting_checkout_failed", extra={"provider": provider, "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    if page.state == PAID:
        settle_found(invoice, page)
    if page.state == PENDING_PAGE:
        raise SpaceControlConflict("checkout_completing", gettext("A payment for this invoice just went through; it will show as paid shortly."))
    if _differs(page.amount, page.currency, invoice):
        return None  # priced for an older amount/currency: never reuse it
    return page.url if page.state == OPEN_PAGE and page.url else None


def _stripe_close(settings_row, handle):
    """Best-effort: expire a superseded Checkout Session. A failure is logged and never blocks the new one."""
    try:
        stripe_api(settings_row).checkout.sessions.expire(handle)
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
    try:
        session = stripe_api(settings_row).checkout.sessions.create(
            params={"mode": "payment", "line_items": [{"quantity": 1, "price_data": {
                "currency": invoice.currency.lower(), "unit_amount": invoice.amount_minor,
                "product_data": {"name": f"Space Works hosting {invoice.number}"}}}],
                "success_url": back + "&paid=1", "cancel_url": back,
                "client_reference_id": str(invoice.pk), "metadata": {"hosting_invoice_id": str(invoice.pk)}},
            # The SDK's own retry of a timed-out create must not open a second page.
            options={"idempotency_key": f"hosting-invoice-{invoice.pk}-{invoice.checkout_marker}"},
        )
        session_id, url = session["id"], session["url"]
        if not isinstance(session_id, str) or not session_id or not isinstance(url, str) or not url:
            raise ValueError("Invalid checkout session.")
    except Exception as exc:  # provider text may carry account details: log the type only
        logger.warning("hosting_checkout_failed", extra={"provider": "stripe", "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    return session_id, url


def _razorpay_link(settings_row, invoice, back):
    # Razorpay refuses a reused reference_id, so every page of one invoice has its own.
    reference = f"{invoice.number}-{invoice.checkout_marker.removeprefix(PENDING).replace('.', '')}"[-40:]
    try:
        response = requests.post(
            "https://api.razorpay.com/v1/payment_links", timeout=TIMEOUT,
            auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret")),
            json={"amount": invoice.amount_minor, "currency": invoice.currency, "reference_id": reference,
                  "description": f"Space Works hosting {invoice.number}", "callback_url": back,
                  "callback_method": "get", "notes": {"hosting_invoice_id": str(invoice.pk)}})
        response.raise_for_status()
        body = response.json()
    except Exception as exc:
        logger.warning("hosting_checkout_failed", extra={"provider": "razorpay", "error_class": type(exc).__name__})
        raise ProviderUnavailable(gettext("The payment provider refused the checkout. Try again later.")) from exc
    return body["id"], body["short_url"]


@permitted(BOTH | {ARCHIVED_SETTLEMENT})
def settle(event):
    """Apply one verified paid event; returns True when this call settled the invoice."""
    from .billing import _clear_checkout, _settle
    if not event or not str(event.get("invoice_id") or "").isdigit():
        return False
    if event.get("failed_session"):
        release_failed_checkout(int(event["invoice_id"]), event["failed_session"], failed=True)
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
        if invoice.makerspace_id is None:  # paid after its space was deleted
            from .mismatch_notice import notify_superadmins
            notify_superadmins(invoice, str(event["reference"])[:200])
        if getattr(event, "session_id", None) not in (None, invoice.provider_session_id):
            _clear_checkout(invoice, None)  # a late success of an earlier page: close the newer one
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
