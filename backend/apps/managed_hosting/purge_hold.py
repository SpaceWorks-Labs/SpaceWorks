"""The final deletion of a space never makes the platform forget money it owes the space (decision 2431).

The extra hosting payments and their refunds are audit rows of the space, so the deletion removes them.
While one is open it is refused; a superadmin who settles it outside the app says so, and that is kept in
the platform audit log with invoice number, provider reference and amount."""
from django.core.exceptions import ValidationError
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.payments.currencies import supported_minor_unit_exponent

from .availability import plans_enabled
from .extra_payments import _recently_made, extra_payments_for
from .models import HostingInvoice


def owed(space):
    """Every extra payment not given back for certain: not refunded, unfinished, or refunded within 45 days."""
    invoices = list(HostingInvoice.objects.filter(makerspace=space).order_by("pk"))
    found = extra_payments_for(invoices) if invoices else {}
    return [{"number": invoice.number, "reference": item["reference"], "currency": item["currency"],
             "amount_minor": invoice.amount_minor if item["amount_minor"] is None else item["amount_minor"],
             "refunded": item["refunded"]}
            for invoice in invoices for item in found.get(invoice.pk, [])
            if not item["refunded"] or _recently_made(item)]


def _line(row):
    exponent = supported_minor_unit_exponent(row["currency"])
    amount = f"{row['amount_minor'] / 10 ** exponent:.{exponent}f} {row['currency'].upper()}"
    values = {"number": row["number"], "amount": amount, "reference": row["reference"]}
    if row["refunded"]:
        return gettext("Invoice %(number)s: %(amount)s (%(reference)s), refunded less than 45 days ago, so the "
                       "refund can still fail.") % values
    return gettext("Invoice %(number)s: %(amount)s (%(reference)s), not refunded.") % values


def hold_lines(space):
    """The reason, the amounts and the next step, as sentences; empty when nothing is open."""
    rows = owed(space)
    if not rows:
        return []
    step = (gettext("Refund it in platform billing and wait until it is certain, or confirm that you settle it "
                    "outside the app.") if plans_enabled() else
            gettext("Hosting billing is switched off, so check or refund this payment in the payment provider's "
                    "dashboard, then confirm that you settle it outside the app."))
    return [gettext("The platform still owes this space an extra hosting payment."), *map(_line, rows), step]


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
                           "amount_minor": row["amount_minor"], "currency": row["currency"]})


def tell_operator_once(space):
    """A scheduled deletion waits: one mail for each open payment, whatever is scheduled again."""
    from .extra_payments import _tell

    for row in owed(space):
        invoice = HostingInvoice.objects.get(number=row["number"])
        _tell(invoice, f"refund-held:{row['reference']}")
