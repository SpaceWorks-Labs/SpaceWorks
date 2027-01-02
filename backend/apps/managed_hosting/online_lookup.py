"""Ask the provider what became of a hosting payment page, so money is found without its webhook
(decision 2274)."""
import logging
from dataclasses import dataclass

import requests
from django.utils.translation import gettext

from apps.payments import stripe_client
from apps.payments.provider_values import provider_dict
from apps.space_controls.errors import SpaceControlConflict
from apps.space_controls.write_policy import BOTH, permitted

from .extra_payments import follow_refund, pending_refunds
from .extra_refund_reading import no_such_payment
from .models import HostingInvoice, HostingInvoiceReceipt, PlatformHostingBillingSettings
from .online_release import release_failed_checkout
from .online_verify import _PaidEvent
from .unclosed_pages import close_page, forget
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
TIMEOUT = 15
PAID, PENDING, OPEN_PAGE, DEAD, FAILED = "paid", "pending", "open", "dead", "failed"


class InvoicePaid(SpaceControlConflict):
    def __init__(self):
        super().__init__("invoice_paid", gettext("This invoice has been paid."))


@dataclass(frozen=True)
class Page:
    state: str
    url: str = ""
    amount: int | None = None
    currency: str = ""
    event: dict | None = None


def _paid(invoice, amount, currency, reference, method, session_id):
    """The same event the webhook builds, so a later webhook is a quiet repeat."""
    event = _PaidEvent({"invoice_id": str(invoice.pk), "amount_minor": amount,
                        "currency": str(currency or "").upper(), "reference": reference, "method": method})
    event.session_id = session_id
    return Page(PAID, event=event)


def stripe_api(settings_row):
    """The platform's client: built in one place so every hosting call has a timeout."""
    return stripe_client.new_client(settings_row.secret("stripe_secret_key")).v1


def _stripe_page(settings_row, handle, invoice):
    session = provider_dict(stripe_api(settings_row).checkout.sessions.retrieve(handle))
    state, url = session["status"], session.get("url")
    amount, currency = session.get("amount_total"), session.get("currency")
    if state == "complete":
        if session.get("payment_status") != "paid":
            return _delayed(settings_row, handle, invoice, session.get("payment_intent"), amount, currency)
        return _paid(invoice, amount, currency, session.get("payment_intent") or handle,
                     HostingInvoiceReceipt.Method.ONLINE_STRIPE, handle)
    return Page(OPEN_PAGE if state == "open" else DEAD, url if isinstance(url, str) else "",
                amount, currency or "")


def _delayed(settings_row, handle, invoice, intent_id, amount, currency):
    """A completed, unpaid page: its PaymentIntent says whether the delayed debit is still coming."""
    if not intent_id:
        return Page(PENDING)
    intent = provider_dict(stripe_api(settings_row).payment_intents.retrieve(intent_id))
    status = intent.get("status")
    if status in ("requires_payment_method", "canceled"):
        return Page(FAILED)  # this page can never be paid
    if status == "succeeded":
        return _paid(invoice, amount, currency, intent_id, HostingInvoiceReceipt.Method.ONLINE_STRIPE, handle)
    return Page(PENDING)


def _razorpay_page(settings_row, handle, invoice):
    response = requests.get(f"https://api.razorpay.com/v1/payment_links/{handle}", timeout=TIMEOUT,
                            auth=(settings_row.razorpay_key_id, settings_row.secret("razorpay_key_secret")))
    response.raise_for_status()
    body = response.json()
    state, url = body["status"], body.get("short_url")
    if state == "paid":
        for row in body.get("payments") or []:
            if row.get("status") == "captured" and row.get("payment_id"):
                return _paid(invoice, row.get("amount"), row.get("currency") or body.get("currency"),
                             row["payment_id"], HostingInvoiceReceipt.Method.ONLINE_RAZORPAY, handle)
    if state not in ("created", "expired", "cancelled"):
        return Page(PENDING)  # part paid, paid without a readable capture, or a state we do not know
    return Page(OPEN_PAGE if state == "created" else DEAD, url if isinstance(url, str) else "",
                body.get("amount"), body.get("currency") or "")


def read_page(settings_row, provider, handle, invoice):
    """What the provider says about one stored page. Raises when it cannot say."""
    reader = {"stripe": _stripe_page, "razorpay": _razorpay_page}[provider]
    return reader(settings_row, handle, invoice)


def settle_found(invoice, page):
    """A paid page met during checkout: record it now and say what happened."""
    from .online import settle

    if settle(page.event) or not HostingInvoice.objects.filter(
            pk=invoice.pk, status=HostingInvoice.Status.OPEN).exists():
        raise InvoicePaid()
    raise SpaceControlConflict("checkout_completing", gettext(
        "A payment for this invoice was received and is waiting for the platform to check it."))


def _apply_page(settings_row, invoice, handle, unpaid):
    from .online import settle

    page = read_page(settings_row, invoice.provider, handle, invoice)
    if page.state == PAID:
        settle(page.event)
    elif page.state == FAILED:
        release_failed_checkout(invoice.pk, handle, failed=True)  # only while it is still the stored page
    elif page.state == OPEN_PAGE:
        unpaid.add(handle)
    elif page.state == DEAD:
        unpaid.add(handle)
        release_failed_checkout(invoice.pk, handle, invoice.provider)  # nothing left to ask about


def _apply_unclosed(settings_row, invoice, provider, handle, unpaid):
    """A page that should have been closed: ask until it is paid, or can no longer be."""
    from .online import settle

    page = read_page(settings_row, provider, handle, invoice)
    if page.state == PAID:
        settle(page.event)  # money for a closed invoice is flagged and the operator told
    elif page.state == OPEN_PAGE:
        unpaid.add(handle)
        if not close_page(settings_row, provider, handle):
            return
    elif page.state == PENDING:
        return
    forget(invoice.pk, provider, handle)


def clear_unclosed(settings_row, invoice):
    """Before a new page: an older one must not be paid, or about to be."""
    for provider, handle in list(invoice.unclosed_pages):
        state = _read_old_page(settings_row, invoice, provider, handle)
        if state == OPEN_PAGE:
            if close_page(settings_row, provider, handle):
                state = DEAD
            else:  # a refused close is also what a page paid this moment answers
                state = _read_old_page(settings_row, invoice, provider, handle)
        if state != OPEN_PAGE:
            forget(invoice.pk, provider, handle)


def _read_old_page(settings_row, invoice, provider, handle):
    """The old page's state; a paid one settles here, a paying or unreadable one refuses the new page."""
    try:
        page = read_page(settings_row, provider, handle, invoice)
    except Exception as exc:
        logger.warning("hosting_payment_lookup_failed", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})
        page = Page(PENDING)
    if page.state == PAID:
        settle_found(invoice, page)
    if page.state == PENDING:
        raise SpaceControlConflict("checkout_completing", gettext(
            "A payment for this invoice just went through; it will show as paid shortly."))
    return page.state


def _apply(settings_row, invoice, provider, handle, unpaid, kind):
    if kind == "refund":
        follow_refund(settings_row, invoice, handle)
    elif kind == "unclosed":
        _apply_unclosed(settings_row, invoice, provider, handle, unpaid)
    else:
        _apply_page(settings_row, invoice, handle, unpaid)


def unpaid_pages():
    """Look up every open invoice's page, settle the paid ones, and return the stored handles that are
    proven unpaid. Any other stored page has an unknown result."""
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    from .online import PENDING as MARKER, _marker_live

    settings_row = PlatformHostingBillingSettings.current()
    unpaid, counts = set(), {}
    rows = HostingInvoice.objects.filter(status=HostingInvoice.Status.OPEN).exclude(provider_session_id="")
    pages = [(row, row.provider, row.provider_session_id, "page") for row in rows.order_by("pk")]
    pages += [(row, provider, handle, "unclosed")
              for row in HostingInvoice.objects.exclude(unclosed_pages=[]).order_by("pk")
              for provider, handle in row.unclosed_pages]
    pages += [(row, "", reference, "refund") for row, reference in pending_refunds()]
    for invoice, provider, handle, kind in pages:
        if handle.startswith(MARKER):
            if not _marker_live(handle):
                unpaid.add(handle)  # a crashed starter: nobody was ever given this page
            continue
        try:
            with permitted(BOTH):
                if invoice.makerspace_id is None:
                    _apply(settings_row, invoice, provider, handle, unpaid, kind)
                else:
                    with fanout_tenant_write(invoice.makerspace_id, operation="hosting_payment_lookup",
                                             counts=counts) as should_process:
                        if should_process:
                            _apply(settings_row, invoice, provider, handle, unpaid, kind)
        except Exception as exc:  # noqa: BLE001 - one invoice must not stop the others
            if not (kind == "refund" and no_such_payment(exc)):  # no list for this payment is an answer
                note_failure("managed_hosting.unpaid_pages", exc)
            logger.warning("hosting_payment_lookup_failed", extra={
                "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})
    return unpaid
