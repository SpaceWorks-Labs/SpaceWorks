"""What each charge of one seat can still be offered when its price drops (decision 2338).

The count itself is `events.place_money`: for each charge that took money for the seat, what
it took and what went back, was declined or is still open. Newest changes are listed first:
they are offered first.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.payments.models import RefundCase
from apps.payments.price_drop import SOURCES

ZERO = Decimal("0")


@dataclass
class SeatCharge:
    payment: object
    #: What this charge took for the seat, and the same before tax added on top.
    paid: Decimal
    price: Decimal
    #: Already returned, declined or recorded as an open item.
    back: Decimal
    #: Still to offer at most, from this charge, for this seat.
    left: Decimal
    #: The rest of the seat's money, that a refund without a place may have paid already: an open item.
    unsure: Decimal = ZERO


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


def type_change_paid(registration):
    from apps.events.models import EventOrder

    return EventOrder.objects.filter(source_registration=registration, kind=EventOrder.Kind.TYPE_CHANGE,
                                     status=EventOrder.Status.PAID).exists()


def seat_charges(registration):
    """`(charges, changed)`. `changed`: a paid ticket-type change holds part of the money."""
    from apps.events.place_money import place_money
    from apps.payments.refund_policy import refundable_balance

    charges = []
    for money in reversed(place_money(registration)):
        left = max(money.offerable - money.open, ZERO)
        unsure = money.unsure
        # Returned in full with nobody named: there is nothing to check and nothing to offer.
        if money.unknown and refundable_balance(money.payment) <= 0:
            left = unsure = ZERO
        charges.append(SeatCharge(money.payment, paid=money.paid, price=money.price,
                                  back=money.returned + money.declined + money.open, left=left,
                                  unsure=unsure))
    return charges, type_change_paid(registration)


def available(payment):
    """What this charge can still be asked to give back: less the cases already waiting."""
    from apps.payments.price_drop import shares

    waiting = sum((case.due_amount for case in payment.refund_cases.all()
                   if case.status in RefundCase.ACTIVE_STATUSES), ZERO)
    return max(shares.refundable_balance(payment) - waiting, ZERO)
