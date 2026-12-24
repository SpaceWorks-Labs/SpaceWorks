"""Forget a hosting checkout that can never be paid (failed delayed payment, expired or cancelled page)."""
from django.db import transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows

from .models import HostingInvoice


def release_failed_checkout(invoice_id, session_id, provider="stripe"):
    """Release the stored session exactly once: a redelivery or a newer page matches no row."""
    rows = HostingInvoice.objects.filter(pk=invoice_id, status=HostingInvoice.Status.OPEN,
                                         provider=provider, provider_session_id=session_id)
    with transaction.atomic():
        invoice = lock_audited_rows(rows, role="write").first()
        if invoice is None or not rows.update(provider_session_id=""):
            return False
        audit.record(None, "managed_hosting.invoice_checkout_released", makerspace=invoice.makerspace,
                     target=invoice, meta={"provider": provider})
    return True
