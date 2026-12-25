"""What a gift still brings in: its amount less the refunds that went through.

Every total that says how much was raised reads this, so a returned gift leaves the public bar,
the supporters, the donor list and the reports together. A gift returned in full counts as no gift.
"""

from collections import defaultdict
from decimal import Decimal

ZERO = Decimal("0")


def returned_amounts(makerspace_id, gift_ids):
    """{gift id: money returned} for these gifts (same rows as `refund_policy.succeeded_total`)."""
    from apps.payments.models import Payment, Refund

    returned = defaultdict(Decimal)
    ids = list(gift_ids)
    if not ids:
        return returned
    rows = Refund.objects.filter(
        payment__makerspace_id=makerspace_id, payment__subject_type=Payment.SubjectType.DONATION,
        payment__subject_id__in=ids, status=Refund.Status.SUCCEEDED, amended_by__isnull=True,
        capture_payment_key="")
    for gift_id, amount in rows.values_list("payment__subject_id", "amount"):
        returned[gift_id] += amount
    return returned


def kept(amount, returned):
    return max(amount - returned, ZERO)
