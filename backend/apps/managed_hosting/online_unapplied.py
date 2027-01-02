"""A provider capture for a hosting invoice that is no longer open (voided, or already settled).

The webhook used to acknowledge it and drop it: the platform held the payer's money and nothing, anywhere,
said so. It now reuses the mismatch record (audit once per provider reference, plus the superadmin inbox row)
so the money is reconciled by hand. The invoice itself is never reopened or edited.
"""

from apps.audit import services as audit
from apps.audit.models import AuditLog

from .models import HostingInvoiceReceipt
from .mismatch_notice import notify_superadmins


def flag_unapplied(invoice, event):
    """Always returns False (nothing was applied)."""
    reference = str(event.get("reference") or "")[:200]
    if HostingInvoiceReceipt.objects.filter(invoice=invoice, method=event.get("method"), reference=reference).exists():
        return False  # a retry of the capture that already settled this invoice
    if AuditLog.objects.filter(action="managed_hosting.invoice_payment_mismatch", target_id=str(invoice.pk),
                               meta__reference=reference).exists():
        return False
    audit.record(None, "managed_hosting.invoice_payment_mismatch", makerspace=invoice.makerspace, target=invoice,
                 meta={"method": event.get("method"), "reference": reference, "reason": f"invoice_{invoice.status}",
                       "paid_amount_minor": event.get("amount_minor"), "paid_currency": event.get("currency"),
                       "invoice_amount_minor": invoice.amount_minor, "invoice_currency": invoice.currency})
    notify_superadmins(invoice, reference)
    return False
