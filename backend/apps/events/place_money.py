"""One place, over every charge that took money for it (backend-B14-r6, backend-B25-r7).

The first ticket's charge holds the place's own part; every paid ticket-type change holds its
difference, on the charge of the person who paid it. For each charge: who paid, what for this place,
and what went back and how. A reader that needs "how much of this seat went back" asks here and
counts nothing itself.

Every amount is money as charged, so tax added on top is inside `paid` as it is inside the refunds, and
`left` may be refunded as it is. `price` is the same part without that tax, for comparing list prices.
"""

from dataclasses import dataclass
from decimal import Decimal

from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.refund_policy import lost_to_dispute, round_down

ZERO = Decimal("0")


@dataclass(frozen=True)
class ChargeMoney:
    payment: object
    payer_id: int | None
    #: What this charge took for this place.
    paid: Decimal
    #: The same part before any tax added on top.
    price: Decimal = ZERO
    #: Paid out, on its way or waiting through a refund case (ordinary, price drop, cheaper ticket).
    case: Decimal = ZERO
    #: Refunded by staff outside every case.
    hand: Decimal = ZERO
    #: Taken back by the payment provider in a lost dispute, never more than was left of `paid`.
    provider: Decimal = ZERO
    #: Open items staff marked as paid back.
    settled: Decimal = ZERO
    #: Recorded as an open item and not yet settled: still owed, not returned.
    open: Decimal = ZERO
    #: Offered for this place (price drop, cheaper ticket) and refused: declined, or cut from an
    #: approval. Nothing went back, and it must not be offered again.
    declined: Decimal = ZERO
    #: The part of `returned` and `open` that lowered the price (price drop, cheaper ticket): the place
    #: cost that much less. The rest of `returned` is money handed back on that cost.
    lowered: Decimal = ZERO
    #: Refunds and disputes on a group's one charge that nobody tied to a place.
    unknown: Decimal = ZERO
    #: The part of `unknown` counted against this place, because the other places' money would not reach
    #: otherwise (`orders_money_back.owed`). Nobody is paid twice; staff see `unknown` in the case.
    taken: Decimal = ZERO

    @property
    def returned(self):
        return self.case + self.hand + self.provider + self.settled

    @property
    def left(self):
        """The most a cancellation may still give back."""
        return max(self.paid - self.returned - self.taken, ZERO)

    @property
    def cost(self):
        """What the place costs on this charge now that its price was lowered (decision 2377)."""
        return max(self.paid - self.lowered, ZERO)

    @property
    def given(self):
        """Returned or recorded as owed on that cost: every refund that did not lower the price."""
        return max(self.returned + self.taken + self.open - self.lowered, ZERO)

    @property
    def offerable(self):
        """The most a price drop or a cheaper ticket may still offer."""
        return max(self.left - self.declined, ZERO)

    @property
    def unsure(self):
        """What a price drop may owe besides, that a refund without a place may have paid already."""
        whole = max(self.paid - self.returned - self.declined - self.open, ZERO)
        return whole - max(self.offerable - self.open, ZERO)


def _lowering(shares, registration):
    """The part of a case's shares that lowered this place's price."""
    from apps.payments.price_drop import SOURCES

    item = f"registration:{registration.pk}"
    return sum((Decimal(str(share.get("share") or 0)) for share in shares
                if (share.get("item") == item and share.get("source") in SOURCES)
                or (share.get("reason_code") == "ticket_type_changed"
                    and share.get("registration_id") == registration.pk)), ZERO)


def _lowered(payment, registration):
    """Price drops and cheaper tickets that went back or wait, on a charge that is this place's alone.
    What staff declined or cut lowered nothing, and neither did a void case."""
    from apps.payments.models import RefundCase

    total = ZERO
    for case in payment.refund_cases.all():
        standing = (*RefundCase.ACTIVE_STATUSES, RefundCase.Status.APPROVED)
        if case.status not in standing or getattr(case, "separate_capture", False):
            continue
        offered = _lowering((case.policy_snapshot or {}).get("shares", []), registration)
        if case.status == RefundCase.Status.APPROVED and case.approved_amount is not None:
            offered -= min(max(case.due_amount - case.approved_amount, ZERO), offered)
        total += offered
    return total


def _declined(payment, registration, seat, approved=None):
    """`approved`: `Returned.approved`, which part of a cut approval went to which place."""
    from apps.payments.models import RefundCase
    from apps.payments.price_drop import SOURCES
    from apps.payments.refund_case_dues import case_dues

    item = f"registration:{registration.pk}" if registration is not None else None
    total = ZERO
    for case in payment.refund_cases.all():
        if case.status not in (RefundCase.Status.DECLINED, RefundCase.Status.APPROVED):
            continue
        shares = (case.policy_snapshot or {}).get("shares", [])
        offered = sum((Decimal(str(share.get("share") or 0)) for share in shares
                       if item and share.get("item") == item and share.get("source") in SOURCES), ZERO)
        if seat is not None:
            offered += sum((due.amount for due in case_dues(case)
                            if due.kind == "type_change" and due.seat_id == seat.pk), ZERO)
        else:
            offered += sum((Decimal(str(share.get("share") or 0)) for share in shares
                            if share.get("reason_code") == "ticket_type_changed"
                            and share.get("registration_id") == registration.pk), ZERO)
        if case.status == RefundCase.Status.DECLINED:
            total += offered
        elif seat is not None and case.pk in (approved or {}):
            total += max(offered - approved[case.pk].get(seat.pk, ZERO), ZERO)
        elif case.approved_amount is not None:  # staff approved less than was due
            total += min(max(case.due_amount - case.approved_amount, ZERO), offered)
    return total


def _own_charge(payment):
    """`(case, hand, provider)` of a charge that paid for this place and nothing else."""
    from apps.payments.models import Refund, RefundCase
    from apps.payments.price_drop import open_items

    hand = open_items.hand_refunds(payment)
    waiting = sum((case.due_amount for case in payment.refund_cases.all()
                   if case.status in RefundCase.ACTIVE_STATUSES and not case.separate_capture), ZERO)
    lost = lost_to_dispute(payment)
    return Refund.counted_total(payment) - hand + waiting, hand, lost


def as_charged(payment, price):
    """A price of this charge with the tax that was added on top of it."""
    snapshot = getattr(payment, "tax_snapshot", None) or {}
    figures = snapshot.get("figures") or {}
    if snapshot.get("inclusive") or not figures:
        return price
    entered = Decimal(snapshot.get("entered_amount") or figures["taxable"])
    gross = Decimal(figures["gross"])
    if entered <= 0 or gross <= entered:
        return price
    return round_down(price * gross / entered, payment.currency)


def _own_price(registration, payment):
    """What the registration's own charge was raised for, before tax. A row from release 1 kept no quote,
    and the event's price may have changed since, so there the charge itself says it."""
    from .service_payments import registration_amount

    if payment is not None and getattr(registration, "quoted_amount", ZERO) is None:
        snapshot = getattr(payment, "tax_snapshot", None) or {}
        entered = None if snapshot.get("inclusive") else snapshot.get("entered_amount")
        return Decimal(entered or payment.amount)
    return Decimal(registration_amount(registration) or 0)


def _disputed(payment, *, lost, own, rest, unknown):
    """`(provider, unknown)`. A lost dispute that with the refunds covers the whole charge took every
    place's price; a smaller one on a group's charge belongs to nobody in particular."""
    from apps.payments.models import Refund

    if not lost:
        return ZERO, unknown
    if own:
        return min(lost, rest), unknown
    if lost + Refund.counted_total(payment) >= payment.amount:
        return rest, unknown
    return ZERO, unknown + lost


def place_charged(seat, payment):
    """`(price, charged)` of one place of an order. A pass is already split from the charged amount."""
    from .models import EventOrder
    from .orders_settlement import place_share

    share = place_share(seat, payment)
    is_pass = getattr(seat.order, "kind", None) == EventOrder.Kind.PASS
    return share, share if is_pass else as_charged(payment, share)


def place_money(registration=None, *, seat=None):
    """`[ChargeMoney]`, the first ticket's charge first, then each paid change, oldest first. A charge
    that was never paid (free, waived, still open) holds nothing and is left out."""
    from apps.payments.price_drop import open_items

    from .models import EventOrder
    from .orders_money_back import room_for
    from .orders_pricing import _registration_payment
    from .orders_returned import one_place_only, returned
    from .orders_settlement import order_payment

    seat = seat or getattr(registration, "order_seat", None)
    registration = registration or seat.registration
    charges = []
    if seat is not None:
        charges.append((order_payment(seat.order), None, one_place_only(seat.order)))
    else:
        payment = _registration_payment(registration)
        charges.append((payment, _own_price(registration, payment), True))
    if registration is not None:
        charges += [(order_payment(order), order.total, True) for order in EventOrder.objects.filter(
            source_registration=registration, kind=EventOrder.Kind.TYPE_CHANGE,
            status=EventOrder.Status.PAID).order_by("paid_at", "pk")]
    recorded = (open_items.rows_for_registration(registration.event.makerspace_id, registration.pk)
                if registration is not None else {})

    result = []
    for index, (payment, part, own) in enumerate(charges):
        if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
            continue
        unknown, approved, room = ZERO, None, None
        if index == 0 and seat is not None:
            price, part = place_charged(seat, payment)
            back = returned(seat.order, payment)
            hand, case, unknown = back.by_hand(seat.pk), back.of(seat.pk) - back.by_hand(seat.pk), back.unknown
            approved = back.approved
            lowered = back.lowered(seat.pk)
            if own:  # nothing else was sold, so a refund nobody named is this place's
                hand, unknown = hand + unknown, ZERO
            lost = _own_charge(payment)[2]
            if not own and (unknown or lost):
                room = room_for(seat, payment, back)
        else:
            price, part = part, as_charged(payment, part)
            case, hand, lost = _own_charge(payment)
            lowered = min(_lowered(payment, registration), case)
        standing = (open_items.outstanding(payment, recorded[payment.pk], seat if index == 0 else None)
                    if payment.pk in recorded else open_items.Standing())
        provider, unknown = _disputed(payment, lost=lost, own=own,
                                      rest=max(part - case - hand - standing.settled, ZERO), unknown=unknown)
        # Price-drop money: offered in a case, or recorded as an open item and open, settled or paid by hand.
        lowered = min(lowered + standing.settled + standing.open + standing.closed,
                      case + hand + standing.settled + standing.open)
        rest = max(part - case - hand - provider - standing.settled, ZERO)
        taken = ZERO if room is None or not unknown else max(rest - room, ZERO)
        result.append(ChargeMoney(
            payment=payment, payer_id=payment.member_id, paid=part, price=price, case=case, hand=hand, provider=provider,
            settled=standing.settled, open=standing.open, lowered=lowered,
            declined=_declined(payment, registration, seat if index == 0 else None, approved),
            unknown=unknown, taken=taken))
    return result
