"""Forget a hosting checkout that can never be paid (failed delayed payment, expired or cancelled page)."""
from functools import partial

from django.db import transaction

from apps.audit import services as audit
from apps.core.lock_order import lock_audited_rows

from .billing_notices import notify
from .models import HostingInvoice


def release_failed_checkout(invoice_id, session_id, provider="stripe", *, failed=False):
    """Release the stored session exactly once: a redelivery or a newer page matches no row.

    `failed`: a delayed payment did not go through, so the billing contacts are told (d15 F3)."""
    rows = HostingInvoice.objects.filter(pk=invoice_id, status=HostingInvoice.Status.OPEN,
                                         provider=provider, provider_session_id=session_id)
    with transaction.atomic():
        invoice = lock_audited_rows(rows, role="write").first()
        if invoice is None or not rows.update(provider_session_id=""):
            return False
        audit.record(None, "managed_hosting.invoice_checkout_released", makerspace=invoice.makerspace,
                     target=invoice, meta={"provider": provider})
        if failed:
            transaction.on_commit(partial(notify, invoice, "payment_failed", slot=session_id), robust=True)
    return True
