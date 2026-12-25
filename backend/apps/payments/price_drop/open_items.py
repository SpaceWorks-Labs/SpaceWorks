"""Money a price drop owes that no refund case can carry (decision 2338).

It stays an open item, one per seat and charge, until staff settle it. It is kept in the
append-only audit log: what was recorded, less what was marked settled and what staff have
refunded by hand on that charge since the first record.
"""

from decimal import Decimal

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.payments.models import Payment, Refund

RECORDED = "pricing.price_drop_uncovered"
SETTLED = "pricing.price_drop_uncovered_settled"
ZERO = Decimal("0")


def hand_refunds(payment, since=None):
    """Money staff returned on this charge outside every refund case."""
    rows = Refund.objects.filter(
        payment=payment, status__in=Refund.COUNTED_STATUSES, amended_by__isnull=True, capture_payment_key="",
        refund_cases__isnull=True).exclude(amends__refund_cases__isnull=False)
    if since is not None:
        rows = rows.filter(created_at__gt=since)
    return sum((row.amount for row in rows), ZERO)


def _rows(makerspace_id, **meta):
    return AuditLog.objects.filter(
        makerspace_id=makerspace_id, action__in=(RECORDED, SETTLED), **meta).order_by("created_at", "pk")


def totals(rows):
    """`{(registration_id, payment_id): {recorded, settled, since}}`."""
    found = {}
    for row in rows:
        key = (row.meta.get("registration_id"), row.meta.get("payment_id"))
        item = found.setdefault(key, {"recorded": ZERO, "settled": ZERO, "since": row.created_at})
        item["recorded" if row.action == RECORDED else "settled"] += Decimal(row.meta.get("amount") or 0)
    return found


def for_registration(makerspace_id, registration_id):
    """`{payment_id: item}` for one seat."""
    rows = _rows(makerspace_id, meta__registration_id=registration_id)
    return {payment_id: item for (_, payment_id), item in totals(rows).items()}


def record(actor, makerspace, registration_id, payment, amount):
    audit.record(actor, "pricing.price_drop_uncovered", makerspace=makerspace, target=payment, meta={
        "registration_id": registration_id, "payment_id": payment.pk, "amount": str(amount),
        "currency": payment.currency})


def open_items(makerspace_id):
    """Everything still owed, oldest first."""
    found = totals(_rows(makerspace_id))
    payments = {row.pk: row for row in Payment.objects.filter(
        makerspace_id=makerspace_id, pk__in=[payment_id for _, payment_id in found])}
    result = []
    for (registration_id, payment_id), item in found.items():
        payment = payments.get(payment_id)
        if payment is None:
            continue
        owed = item["recorded"] - item["settled"] - hand_refunds(payment, item["since"])
        if owed > 0:
            result.append({"registration_id": registration_id, "payment_id": payment_id,
                           "label": payment.subject_label or "", "amount": str(owed),
                           "currency": payment.currency, "since": item["since"]})
    return result


@transaction.atomic
def settle(actor, makerspace, registration_id, payment_id):
    """Staff say the money was dealt with; a row is appended, nothing is edited."""
    from apps.makerspaces.locking import lock_makerspaces

    lock_makerspaces([makerspace.pk], role="write")
    item = next((row for row in open_items(makerspace.pk)
                 if (row["registration_id"], row["payment_id"]) == (registration_id, payment_id)), None)
    if item is None:
        raise NotFound(gettext("Open item not found."))
    audit.record(actor, "pricing.price_drop_uncovered_settled", makerspace=makerspace,
                 target=Payment.objects.get(pk=payment_id), meta={
                     "registration_id": registration_id, "payment_id": payment_id, "amount": item["amount"],
                     "currency": item["currency"]})
