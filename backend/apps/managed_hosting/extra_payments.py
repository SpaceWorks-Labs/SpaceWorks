"""Money that arrived for an invoice that was already settled or void: the operator sees it and may
send it back. Nothing is refunded without that press (decision 2274)."""
import logging

import requests
from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.core.lock_order import lock_audited_rows
from apps.makerspaces.lifecycle_authority import require_platform_superadmin
from apps.space_controls.errors import SpaceControlConflict

from .models import HostingInvoice, PlatformHostingBillingSettings

logger = logging.getLogger(__name__)
FOUND = "managed_hosting.invoice_payment_mismatch"
REFUNDED = "managed_hosting.invoice_extra_payment_refunded"
PREFIX = "invoice_"  # reason of money for a closed invoice: "invoice_paid" or "invoice_void"


def extra_payments_for(invoices):
    """{invoice pk: [payment]} with one query for a whole list."""
    by_id = {invoice.pk: invoice for invoice in invoices}
    rows = AuditLog.objects.filter(action__in=(FOUND, REFUNDED),
                                   target_id__in=[str(pk) for pk in by_id]).order_by("pk")
    found, refunded = {}, set()
    for row in rows:
        key = (int(row.target_id), str(row.meta.get("reference") or ""))
        if row.action == REFUNDED:
            refunded.add(key)
        elif str(row.meta.get("reason") or "").startswith(PREFIX):
            found[key] = {"reference": key[1], "method": row.meta.get("method") or "",
                          "amount_minor": row.meta.get("paid_amount_minor"),
                          "currency": row.meta.get("paid_currency") or by_id[key[0]].currency}
    out = {pk: [] for pk in by_id}
    for key, item in found.items():
        out[key[0]].append({**item, "refunded": key in refunded})
    return out


def refund_extra_payment(actor, invoice_id, reference):
    require_platform_superadmin(actor)
    invoice = HostingInvoice.objects.filter(pk=invoice_id).first()
    found = extra_payments_for([invoice])[invoice.pk] if invoice else []
    item = next((row for row in found if row["reference"] == reference), None)
    if item is None:
        raise NotFound()
    if item["refunded"]:
        raise SpaceControlConflict("already_refunded", gettext("This payment has already been refunded."))
    _send(PlatformHostingBillingSettings.load(), invoice, item)  # outside the lock
    with transaction.atomic():
        lock_audited_rows(HostingInvoice.objects.filter(pk=invoice_id), role="lock_only").get()
        if not AuditLog.objects.filter(action=REFUNDED, target_id=str(invoice_id), meta__reference=reference).exists():
            audit.record(actor, REFUNDED, makerspace=invoice.makerspace, target=invoice, meta={
                "reference": reference, "amount_minor": item["amount_minor"], "currency": item["currency"]})
    return invoice


def _send(settings_row, invoice, item):
    from .online_lookup import TIMEOUT, stripe_api

    try:
        if item["method"] == "online_razorpay":
            requests.post(f"https://api.razorpay.com/v1/payments/{item['reference']}/refund", timeout=TIMEOUT,
                          json={}, auth=(settings_row.razorpay_key_id,
                                         settings_row.secret("razorpay_key_secret"))).raise_for_status()
        else:
            stripe_api(settings_row).refunds.create(
                params={"payment_intent": item["reference"]},
                options={"idempotency_key": f"hosting-extra-{invoice.pk}-{item['reference']}"})
    except Exception as exc:
        logger.warning("hosting_extra_refund_failed", extra={
            "hosting_invoice_id": invoice.pk, "error_class": type(exc).__name__})
        raise SpaceControlConflict("refund_refused", gettext(
            "The payment provider did not make the refund. Check the payment at the provider.")) from exc
