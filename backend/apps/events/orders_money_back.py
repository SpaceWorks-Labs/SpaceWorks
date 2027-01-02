"""A place whose money went back (decision 2265): it is never filled again, and staff can give one back.

A refund changes neither the order's status nor the payment's, so every way of filling a paid
place asks here first. A place follows only its own money (`orders_returned`): what went back for
another place of the order takes nothing from it. The answer is read under the payment row lock,
the lock each refund is decided under, taken after the seat lock: either the refund sees the place
taken, or the place sees the refund. A refund that fails later frees its money again, and the place.
"""

from decimal import Decimal

from django.db.models import Sum
from django.utils.translation import gettext

from apps.payments.constants import PAID_PAYMENT_STATUSES

from .models import EventOrder, EventOrderSeat
from .orders_errors import OrderRefused
from .orders_returned import returned
from .services_write_boundary import event_write

ZERO = Decimal("0")


def _kept_fee(payment):
    """What the refund policy keeps of a cancelled place."""
    from apps.payments.refund_policy import _space_currency, area_policy
    policy = area_policy(payment, "events")
    if policy is None or _space_currency(payment.makerspace) != payment.currency:
        return ZERO
    return Decimal(policy.cancellation_fee)


def _worth(share, fee):
    """How much of a place's price must go back until nothing but the fee is left of it."""
    return share - fee if ZERO < fee < share else share


def _spare_unknown(back, shares, void):
    """Refunds without a place, after the places that ended took their part of them."""
    return max(back.unknown - sum((max(shares[pk] - back.of(pk), ZERO) for pk in void), ZERO), ZERO)


def place_is_back(seat_id, back, shares, void, fee, *, partly):
    """`shares`: the price of every place of the order. A price drop alone never ends a place."""
    worth = {pk: _worth(share, fee) for pk, share in shares.items()}
    own = back.of(seat_id)
    if own > 0 and own >= worth[seat_id]:
        return True
    if back.unknown > 0 and back.unknown >= sum((max(worth[pk] - back.of(pk), ZERO) for pk in shares), ZERO):
        return True
    return partly and (own > back.lowered(seat_id) or _spare_unknown(back, shares, void) > 0)


def _shares(order, payment):
    """What was charged for every place (tax included, as the money given back is), and the ended places."""
    from .place_money import place_charged
    seats = list(order.seats.select_related("order", "line__order"))
    return ({row.pk: place_charged(row, payment)[1] for row in seats},
            {row.pk for row in seats if row.status == EventOrderSeat.Status.VOID})


def money_back(seat, *, partly=False, locked=True):
    """True when no money is left behind this place (caller holds the seat lock; `locked=False` only reads).

    `partly` also counts a part of its money: a person may still take such a place, but nothing
    fills it by itself. A waived or free order has no money to give back and stays fillable.
    """
    from apps.payments.refund_policy import unrefunded_balance

    from .orders_settlement import order_payment
    order = seat.order
    if order.total <= 0:
        return False
    payment = order_payment(order, locked=locked)
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return False
    if unrefunded_balance(payment) <= 0:
        return True
    return place_is_back(seat.pk, returned(order, payment), *_shares(order, payment), _kept_fee(payment), partly=partly)


def places_back(registrations, *, partly):
    """The ids of those registrations whose paid place lost its money (caller holds the event lock)."""
    seats = EventOrderSeat.objects.select_related("order").filter(registration__in=registrations).order_by("pk")
    return {seat.registration_id for seat in seats if money_back(seat, partly=partly)}


def require_place_money(registration):
    """Staff cannot confirm somebody whose ticket was already paid back."""
    if places_back([registration], partly=False):
        raise OrderRefused("place_refunded", gettext(
            "The money for this place was given back, so this person cannot be confirmed. Decline the registration."))


def owed(seat_id, back, shares, void, *, total, balance, waiting):
    """One place's price less what it already got back, never out of another place's money.

    What the other live places still hold and the order's fee cost stay with them. A refund nobody
    tied to a place counts as taken from here, so nobody is paid twice; staff see it before they act.
    """
    others = sum((max(share - back.of(pk), ZERO) for pk, share in shares.items() if pk != seat_id and pk not in void), ZERO)
    fees = max(total - sum(shares.values(), ZERO) - back.no_place, ZERO)
    return max(min(shares[seat_id] - back.of(seat_id), balance - waiting - others - fees), ZERO)


def room_for(seat, payment, back):
    """`owed`, for one place as the ledger stands now. `back`: `orders_returned.returned` of its order."""
    from apps.payments.models import RefundCase
    from apps.payments.refund_policy import refundable_balance
    waiting = RefundCase.objects.filter(
        payment=payment, status__in=RefundCase.ACTIVE_STATUSES, separate_capture=False,
    ).aggregate(total=Sum("due_amount"))["total"] or ZERO
    return owed(seat.pk, back, *_shares(seat.order, payment), total=payment.amount,
                balance=refundable_balance(payment), waiting=waiting)


def owed_for(seat, payment):
    """What staff still give back for a place: the count a cancellation by its holder uses too (B25-r9 O5)."""
    from .place_money import place_money
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return ZERO
    left = sum((max(charge.left - charge.open, ZERO) for charge in place_money(seat=seat)
                if charge.payment.pk == payment.pk), ZERO)
    return min(left, room_for(seat, payment, returned(seat.order, payment)))


@event_write(permission="manage_registrations")
def give_back_place(event, *, actor, seat_id):
    """Staff end one paid place nobody has taken; the order's other places stay as they are."""
    from .orders_settlement import order_payment, _void_duplicate_seat
    from .ticketing_edit import _promote_waitlist
    seat = (EventOrderSeat.objects.select_for_update(of=("self",)).select_related("order", "line__order", "event")
            .filter(pk=seat_id, event=event).first())
    if seat is None or seat.status != EventOrderSeat.Status.UNCLAIMED or seat.order.status != EventOrder.Status.PAID:
        raise OrderRefused("place_not_empty", gettext(
            "Only a paid place that nobody has taken can be given back. Load the order again."))
    payment = order_payment(seat.order, locked=True)
    _void_duplicate_seat(seat, actor=actor, payment=payment, amount=owed_for(seat, payment), given_back=True)
    _promote_waitlist(event, actor)
    return seat
