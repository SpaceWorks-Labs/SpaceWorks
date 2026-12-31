"""The final deletion of a space never makes the platform forget money it owes the space (decision 2431).

The extra hosting payments and their refunds are audit rows of the space, so the deletion removes them.
While one is open it is refused; a superadmin who settles it outside the app says so, and that is kept in
the platform audit log with invoice number, provider reference and amount."""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.audit.models import AuditLog

from .availability import plans_enabled
from .billing_notices import amount_text
from .extra_payments import LATE_FAILURE_WINDOW, _recently_made, extra_payments_for
from .extra_refund_reading import FOUND
from .models import HostingInvoice, HostingInvoiceReceipt


def owed(space):
    """Every extra payment not given back for certain: not refunded, unfinished, or refunded within 45 days;
    and a wrong-amount payment on an invoice that is still open, which nothing can refund yet."""
    invoices = list(HostingInvoice.objects.filter(makerspace=space).order_by("pk"))
    found = extra_payments_for(invoices) if invoices else {}
    unrecorded = _on_open_invoices(invoices, found)
    rows = []
    for invoice in invoices:
        for item in found.get(invoice.pk, []) + unrecorded.get(invoice.pk, []):
            if item["refunded"] and not _recently_made(item):
                continue
            amount = invoice.amount_minor if item["amount_minor"] is None else item["amount_minor"]
            rows.append({"number": invoice.number, "reference": item["reference"], "currency": item["currency"],
                         "amount_minor": amount, "refunded": item["refunded"],
                         # What the app itself can vouch for: all of it, the part the provider sent back, or nothing.
                         "returned_minor": amount if item["refunded"] else item.get("returned_minor") or 0,
                         "invoice_open": item.get("invoice_open", False),
                         "certain_on": (item["refunded_at"] + LATE_FAILURE_WINDOW).date().isoformat()
                         if item["refunded"] else None})
    return rows


def _on_open_invoices(invoices, found):
    """{invoice pk: [payment]} flagged on an open invoice and not recorded as its receipt."""
    open_ones = {invoice.pk: invoice for invoice in invoices if getattr(invoice, "status", "") == "open"}
    if not open_ones:
        return {}
    taken = set(HostingInvoiceReceipt.objects.filter(invoice_id__in=open_ones).values_list("invoice_id", "reference"))
    seen = {(pk, item["reference"]) for pk, items in found.items() for item in items}
    out = {}
    for row in AuditLog.objects.filter(action=FOUND, target_id__in=[str(pk) for pk in open_ones]).order_by("pk"):
        key = (int(row.target_id), str(row.meta.get("reference") or ""))
        if key in taken or key in seen:
            continue
        seen.add(key)
        out.setdefault(key[0], []).append({
            "reference": key[1], "amount_minor": row.meta.get("paid_amount_minor"), "refunded": False,
            "currency": row.meta.get("paid_currency") or open_ones[key[0]].currency, "invoice_open": True})
    return out


def _line(row):
    values = {"number": row["number"], "reference": row["reference"],
              "amount": f"{amount_text(row['amount_minor'], row['currency'])} {row['currency'].upper()}"}
    if row["refunded"]:
        return gettext("Invoice %(number)s: %(amount)s (%(reference)s), refunded less than 45 days ago, so the "
                       "refund can still fail.") % values
    if row["invoice_open"]:
        return gettext("Invoice %(number)s: %(amount)s (%(reference)s), paid with a wrong amount while the "
                       "invoice is still open.") % values
    return gettext("Invoice %(number)s: %(amount)s (%(reference)s), not refunded.") % values


def _next_step(rows):
    """What can really be done now, for the rows that are open."""
    waiting = [row for row in rows if row["refunded"]]
    if len(waiting) == len(rows):
        return gettext("The refunds were made. Wait until %(date)s, when they are certain, or confirm that you "
                       "settle it outside the app.") % {"date": max(row["certain_on"] for row in waiting)}
    if not plans_enabled():
        return gettext("Hosting billing is switched off, so check or refund this payment in the payment provider's "
                       "dashboard, then confirm that you settle it outside the app.")
    if any(row["invoice_open"] for row in rows):
        return gettext("Record the payment or void the invoice first in platform billing; then it can be refunded. "
                       "Or confirm that you settle it outside the app.")
    return gettext("Refund it in platform billing and wait until it is certain, or confirm that you settle it "
                   "outside the app.")


def hold_lines(space):
    """The reason, the amounts and the next step, as sentences; empty when nothing is open."""
    rows = owed(space)
    if not rows:
        return []
    return [gettext("The platform still owes this space an extra hosting payment."), *map(_line, rows),
            _next_step(rows)]


class PurgeRefusedHostingMoney(ValidationError):
    """Typed 409 `purge_refused_hosting_money`; ``hosting`` lists what is open."""

    code = "purge_refused_hosting_money"

    def __init__(self, lines, rows):
        self.hosting = rows
        super().__init__(" ".join(lines), code=self.code)


def require_returned(space, actor, confirmed):
    """Refuse the deletion while money is open; a confirmation is recorded and lets it go on."""
    rows = owed(space)
    if not rows:
        return
    if not confirmed:
        raise PurgeRefusedHostingMoney(hold_lines(space), rows)
    for row in rows:
        audit.record(actor, "managed_hosting.extra_payment_settled_outside", makerspace=None, target=None,
                     meta={"number": row["number"], "reference": row["reference"],
                           "amount_minor": row["amount_minor"], "currency": row["currency"],
                           "refunded": row["refunded"], "returned_minor": row["returned_minor"]})


def tell_operator_once(space):
    """A scheduled deletion waits: one mail for each open payment, whatever is scheduled again."""
    from .extra_payments import _tell

    for row in owed(space):
        invoice = HostingInvoice.objects.get(number=row["number"])
        # One marker for each next step, so a payment whose step changed is told again.
        step = (f"refund-held-wait:{row['certain_on']}" if row["refunded"]
                else "refund-held-open" if row["invoice_open"] else "refund-held")
        _tell(invoice, f"{step}:{row['reference']}")
