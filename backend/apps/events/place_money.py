"""One place, over every charge that took money for it (backend-B14-r6, backend-B25-r7).

The first ticket's charge holds the place's own part; every paid ticket-type change holds its
difference, on the charge of the person who paid it. For each charge: who paid, what for this place,
and what went back and how. A reader that needs "how much of this seat went back" asks here and
counts nothing itself.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.payments.constants import PAID_PAYMENT_STATUSES

ZERO = Decimal("0")


@dataclass(frozen=True)
class ChargeMoney:
    payment: object
    payer_id: int | None
    #: What this charge took for this place.
    paid: Decimal
    #: Paid out, on its way or waiting through a refund case (ordinary, price drop, cheaper ticket).
    case: Decimal = ZERO
    #: Refunded by staff outside every case.
    hand: Decimal = ZERO
    #: Taken back by the payment provider in a lost dispute, on a charge that is this place's alone.
    provider: Decimal = ZERO
    #: Open items staff marked as paid back.
    settled: Decimal = ZERO
    #: Recorded as an open item and not yet settled: still owed, not returned.
    open: Decimal = ZERO
    #: Price-drop money offered and declined: nothing went back, but it was decided.
    declined: Decimal = ZERO
    #: Refunds on a group's one charge that nobody tied to a place.
    unknown: Decimal = ZERO

    @property
    def returned(self):
        return self.case + self.hand + self.provider + self.settled

    @property
    def left(self):
        return max(self.paid - self.returned, ZERO)


def _declined(payment, item):
    from apps.payments.models import RefundCase
    from apps.payments.price_drop import SOURCES

    return sum((Decimal(str(share.get("share") or 0))
                for case in payment.refund_cases.all() if case.status == RefundCase.Status.DECLINED
                for share in (case.policy_snapshot or {}).get("shares", [])
                if share.get("item") == item and share.get("source") in SOURCES), ZERO)


def _own_charge(payment):
    """`(case, hand, provider)` of a charge that paid for this place and nothing else."""
    from apps.payments.models import Refund, RefundCase
    from apps.payments.price_drop import open_items

    hand = open_items.hand_refunds(payment)
    waiting = sum((case.due_amount for case in payment.refund_cases.all()
                   if case.status in RefundCase.ACTIVE_STATUSES and not case.separate_capture), ZERO)
    lost = sum((row.amount for row in payment.disputes.all() if row.status == "lost"), ZERO)
    return Refund.counted_total(payment) - hand + waiting, hand, lost


def place_money(registration=None, *, seat=None):
    """`[ChargeMoney]`, the first ticket's charge first, then each paid change, oldest first. A charge
    that was never paid (free, waived, still open) holds nothing and is left out."""
    from apps.payments.price_drop import open_items

    from .models import EventOrder
    from .orders_pricing import _registration_payment
    from .orders_returned import returned
    from .orders_settlement import order_payment, place_share
    from .service_payments import registration_amount

    seat = seat or getattr(registration, "order_seat", None)
    registration = registration or seat.registration
    item = f"registration:{registration.pk}" if registration is not None else ""
    charges = []
    if seat is not None:
        charges.append((order_payment(seat.order), None, seat.order.seats.count() == 1))
    else:
        charges.append((_registration_payment(registration), Decimal(registration_amount(registration) or 0), True))
    if registration is not None:
        charges += [(order_payment(order), order.total, True) for order in EventOrder.objects.filter(
            source_registration=registration, kind=EventOrder.Kind.TYPE_CHANGE,
            status=EventOrder.Status.PAID).order_by("paid_at", "pk")]
    recorded = (open_items.for_registration(registration.event.makerspace_id, registration.pk)
                if registration is not None else {})

    result = []
    for index, (payment, part, own) in enumerate(charges):
        if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
            continue
        unknown = ZERO
        if index == 0 and seat is not None:
            part = place_share(seat, payment)
            back = returned(seat.order, payment)
            hand, case, unknown = back.by_hand(seat.pk), back.of(seat.pk) - back.by_hand(seat.pk), back.unknown
            provider = _own_charge(payment)[2] if own else ZERO
        else:
            case, hand, provider = _own_charge(payment)
        kept = recorded.get(payment.pk) or {"recorded": ZERO, "settled": ZERO, "since": None}
        since = open_items.hand_refunds(payment, kept["since"]) if own and kept["since"] is not None else ZERO
        result.append(ChargeMoney(
            payment=payment, payer_id=payment.member_id, paid=part, case=case, hand=hand, provider=provider,
            settled=kept["settled"], open=max(kept["recorded"] - kept["settled"] - since, ZERO),
            declined=_declined(payment, item), unknown=unknown))
    return result
