"""The shop receipt (`shop.receipts`, Q-S15): the L5 document, itemised for the counter.

The ledger issues the numbered receipt -- or tax invoice when tax is on -- in the space's
financial-year series shared with all other income (L5); the shop never numbers its own.
This builds what the receipt screen prints at 80 mm and A4: the space's name (and GSTIN),
the L5 document number and title, the itemised lines (HSN code and rate with `shop.tax`
on), the totals, how it was paid and the pickup code. The buyer's personal details are
not on it beyond the name the buyer gave.
"""

from django.db import transaction
from django.utils.translation import gettext

from apps.core.closing_receipt import closing_receipt
from apps.core.lock_order import lock_makerspaces
from apps.makerspaces.platform import feature_enabled

from .errors import ShopRefused
from .orders_core import order_payment
from apps.payments.constants import (
    PAID_OR_WAIVED_PAYMENT_STATUSES, PAYMENT_PAID_OFFLINE, PAYMENT_PAID_ONLINE, PAYMENT_WAIVED, money_taken,
)


def _document(payment):
    if payment is None:
        return None
    return payment.documents.filter(kind="receipt", reverses__isnull=True, reversed_by__isnull=True).order_by(
        "-issued_at", "-pk").first()


def _method(payment, document):
    """How the money came in. Paid online is "online" whatever the document holds: an online receipt stores the
    provider (``stripe``) as its settlement method, which is not a method (line-web-04a-r6 F1). A waived or unpaid
    charge has none (r4 F3). Paid at the desk: the document's method, else the desk's receipt."""
    if payment is not None and payment.status == PAYMENT_PAID_ONLINE:
        return "online"
    if payment is not None and not money_taken(payment.status):
        return ""
    if getattr(document, "settlement_method", ""):
        return document.settlement_method
    if payment is not None and payment.status == PAYMENT_PAID_OFFLINE:
        settlement = payment.manual_settlements.order_by("-pk").first()
        return getattr(settlement, "method", "") or ""
    return ""


def receipt_payload(order):
    space = order.makerspace
    payment = order_payment(order)
    document = _document(payment)
    shop_tax = feature_enabled(space, "shop.tax")
    breakdown = getattr(document, "tax_breakdown", None) or {}
    lines = [{"label": line.label, "sku": line.sku, "quantity": line.quantity, "unit_amount": line.unit_amount,
              "discount_amount": line.discount_amount, "line_total": line.line_total,
              "hsn_code": line.hsn_code if shop_tax else "", "tax_rate_bps": line.tax_rate_bps if shop_tax else None,
              "tax_amount": line.tax_amount if shop_tax else None} for line in order.lines.all()]
    return {
        # The date prints on the space's clock, as the PDF's does (line-web-04a-r4 F2).
        "space_timezone": getattr(space, "timezone", "") or "",
        "order_id": order.pk, "space_name": space.name, "supplier_gstin": breakdown.get("supplier_gstin", "") or "",
        "document_number": getattr(document, "number", "") or "", "document_title": breakdown.get("title") or
        ("Receipt" if document else ""), "issued_at": getattr(document, "issued_at", None) or order.paid_at,
        "buyer_name": order.guest_name if order.is_guest else "", "pickup_code": order.pickup_code,
        "channel": order.channel, "currency": order.currency, "lines": lines, "subtotal": order.subtotal,
        "discount_total": order.discount_total, "tax_total": order.tax_total, "total": order.amount_due,
        # Same rule as the buyer's order view: tax added on top leaves amount_due above the frozen net total, so the
        # receipt reads "Tax", not "Tax included" (line-web-04a-r3 F5).
        "tax_inclusive": order.tax_total > 0 and order.amount_due == order.total,
        "status": order.status, "paid": payment is None or payment.status in PAID_OR_WAIVED_PAYMENT_STATUSES,
        # Waived: settled, but nothing was charged, so the receipt never says "Paid" (line-web-04a-r4 F3).
        "waived": payment is not None and payment.status == PAYMENT_WAIVED,
        "method": _method(payment, document),
        "notes": breakdown.get("notes") or [],
    }


def email_receipt(order, address="", *, actor=None, confirm_other=False):
    """Email the receipt to the typed ``address`` for this send, else to the buyer's own.

    Returns ``{"sent", "reason"}``. An address other than the order's own needs ``confirm_other`` and is
    audited; on a desk sale without a member it also replaces the order's address. The same order and address
    wait two minutes (``already_sent``). The mail goes after the order's own change is committed, and the audit
    entry records what happened, never an address, not even a masked one."""
    from apps.integrations.mail_outcome import send_once

    from .receipt_mail import send_receipt

    with transaction.atomic():
        lock_makerspaces((order.makerspace_id,), role="write", for_pii=True, serialize=True)
        order = type(order).objects.select_for_update(of=("self",)).get(
            pk=order.pk, makerspace_id=order.makerspace_id)
        to = (address or "").strip()[:254]
        saved = bool(to and not order.buyer_id and not order.guest_email)
        own = (order.buyer.email if order.buyer_id else order.guest_email) or ""
        other = bool(to) and not saved and to.casefold() != own.casefold()
        if other and not confirm_other:
            raise ShopRefused("confirm_other_address", gettext(
                "This is not the address on the order. Confirm that you want to send the receipt there."))
        replaced = False
        if other and order.channel == type(order).Channel.POS and not order.buyer_id:
            # The till's address was never confirmed by anybody: the correction staff confirmed replaces it, so an
            # empty resend never reaches the stranger again. An online guest proved theirs with a code; it stays.
            replaced = True
        if saved or replaced:
            order.guest_email = to  # scoped PII: saved through the encrypting model, never .update()
            order.save(update_fields=["guest_email"])
        to = to or own
        if not to:
            raise ShopRefused("receipt_no_address", gettext("Enter an email address to send the receipt to."))
    outcome = send_once(f"shop-receipt:{order.pk}", to, lambda: send_receipt(order, to))
    from apps.audit import services as audit

    with closing_receipt(order.makerspace_id) as receipt:  # the mail has left, even if the space closed meanwhile
        audit.record(actor, "shop.receipt_emailed", makerspace=receipt.space, target=order,
                     meta={"guest_email_saved": saved, **({"other_address": True} if other else {}),
                           **({"address_replaced": True} if replaced else {}),
                           "sent": outcome["sent"], "reason": outcome["reason"]})
    return outcome
