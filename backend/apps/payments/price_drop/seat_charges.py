"""Which charges took the money for one seat, and what each still holds of it (decision 2338).

The first charge holds the seat's own part; every paid ticket-type change holds its
difference, on the charge of the person who paid it. From each part come off what was
already offered back for this seat, what staff refunded by hand, and what is recorded as an
open item. Newest changes are listed first: they are offered first.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import RefundCase
from apps.payments.price_drop import SOURCES, open_items

ZERO = Decimal("0")


@dataclass
class SeatCharge:
    payment: object
    #: Still to give back at most, from this charge, for this seat.
    left: Decimal
    #: Refunded by hand for this seat on this charge (already out of `left`).
    hand: Decimal = ZERO


def offered(payment, item):
    """Price-drop money offered on this charge for this seat. A void case returned nothing
    of its own: the refund that voided it is counted as a refund made by hand."""
    total = ZERO
    for case in payment.refund_cases.all():
        if case.status == RefundCase.Status.VOID:
            continue
        for share in (case.policy_snapshot or {}).get("shares", []):
            if share.get("item") == item and share.get("source") in SOURCES:
                total += Decimal(str(share.get("share") or 0))
    return total


def sources(registration):
    """`(first, changes, downgraded)`: `(payment, part, own)` of the first charge and of every
    paid type change (newest first), and what a cheaper ticket already gave back. `own`: the
    charge is this seat's alone, so a refund made by hand on it is about this seat."""
    from apps.events.models import EventOrder, EventOrderDue
    from apps.events.orders_pricing import _refunded_type_changes, _registration_payment
    from apps.events.orders_refunds import seat_share
    from apps.events.orders_settlement import order_payment
    from apps.events.service_payments import registration_amount

    seat = getattr(registration, "order_seat", None)
    if seat is not None:
        first = (order_payment(seat.order), seat_share(seat), seat.order.seats.count() == 1)
        downgraded = sum((due.amount for due in EventOrderDue.objects.filter(
            seat=seat, kind=EventOrderDue.Kind.TYPE_CHANGE)), ZERO)
    else:
        payment = _registration_payment(registration)
        first = (payment, Decimal(registration_amount(registration) or 0), True)
        downgraded = _refunded_type_changes(payment, registration) if payment is not None else ZERO
    changes = [(order_payment(order), order.total, True) for order in EventOrder.objects.filter(
        source_registration=registration, kind=EventOrder.Kind.TYPE_CHANGE, status=EventOrder.Status.PAID,
    ).order_by("-paid_at", "-pk")]
    return first, changes, downgraded


def seat_charges(registration):
    """`(charges, changed)`. `changed`: the seat ever moved to another ticket type."""
    first, changes, downgraded = sources(registration)
    changed = bool(changes) or downgraded > ZERO
    item = f"registration:{registration.pk}"
    recorded = open_items.rows_for_registration(registration.event.makerspace_id, registration.pk)
    rows = [first, *changes]
    charges = {}
    # A cheaper ticket was paid back from the first charge, and beyond that from the changes.
    for index, (payment, part, own) in enumerate(rows):
        if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
            continue
        taken = min(downgraded, part)
        downgraded -= taken
        left = max(part - taken - offered(payment, item), ZERO)
        # A refund on a group order's one charge cannot be told apart from another seat's.
        kept = recorded.get(payment.pk, [])
        refunds = open_items.place_refunds(payment) if own else []
        hand = min(sum((amount for _when, amount in refunds), ZERO), left)
        left -= hand
        if own:  # an open item a hand refund already paid is not taken off twice
            standing = open_items.replay(kept, refunds)
            left -= standing.open + standing.settled
        else:
            left -= sum((Decimal(row.meta.get("amount") or 0) for row in kept
                         if row.action == open_items.RECORDED), ZERO)
        charges[index] = SeatCharge(payment, max(left, ZERO), hand)
    ordered = [charges[index] for index in [*range(1, len(rows)), 0] if index in charges]
    return ordered, changed


def available(payment):
    """What this charge can still be asked to give back: less the cases already waiting."""
    from apps.payments.price_drop import shares

    waiting = sum((case.due_amount for case in payment.refund_cases.all()
                   if case.status in RefundCase.ACTIVE_STATUSES), ZERO)
    return max(shares.refundable_balance(payment) - waiting, ZERO)
