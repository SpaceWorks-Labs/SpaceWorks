"""Pages whose close the provider has not confirmed: kept and asked about until the result is known
(decision 2274), also after the invoice was settled, voided or given a newer page."""
from django.db import transaction

from apps.core.lock_order import lock_audited_rows

from .models import HostingInvoice


def _change(invoice_id, provider, handle, *, keep):
    with transaction.atomic():
        invoice = lock_audited_rows(HostingInvoice.objects.filter(pk=invoice_id), role="lock_only").first()
        if invoice is None:
            return
        pages = [page for page in invoice.unclosed_pages if page != [provider, handle]]
        if keep:
            pages.append([provider, handle])
        if pages != invoice.unclosed_pages:
            HostingInvoice.objects.filter(pk=invoice_id).update(unclosed_pages=pages)


def remember(invoice_id, provider, handle):
    _change(invoice_id, provider, handle, keep=True)


def forget(invoice_id, provider, handle):
    _change(invoice_id, provider, handle, keep=False)


def close_page(settings_row, provider, handle):
    """True only when the provider confirmed that the page can no longer be paid."""
    from .online import _razorpay_close, _stripe_close

    closer = {"stripe": _stripe_close, "razorpay": _razorpay_close}.get(provider)
    return bool(closer and closer(settings_row, handle))


def close_or_keep(settings_row, invoice, provider, handle):
    if not close_page(settings_row, provider, handle):
        remember(invoice.pk, provider, handle)
