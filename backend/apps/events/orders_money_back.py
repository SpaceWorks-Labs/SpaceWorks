"""A place whose money went back (decision 2265): it is never filled again, and staff can give one back.

A refund changes neither the order's status nor the payment's, so every way of filling a paid
place asks here first. The answer is read under the payment row lock, the lock each refund is
decided under, taken after the seat lock: either the refund sees the place taken, or the place
sees the refund. A refund that fails later frees its money again, and the place with it.
"""

from decimal import Decimal

from django.db.models import Sum
from django.utils.translation import gettext

from apps.payments.constants import PAID_PAYMENT_STATUSES

from .models import EventOrder, EventOrderSeat
from .orders_errors import OrderRefused
from .services_write_boundary import event_write

ZERO = Decimal("0")


def money_back(order, *, partly=False):
    """True when no money is left behind this order's places (caller holds the seat lock).

    `partly` also counts a refund that belongs to no place given back before: nobody said which
    place it was for, so nothing is filled by itself any more. A waived or free order has no
    money to give back and stays fillable.
    """
    from apps.payments.refund_policy import refundable_balance

    from .orders_settlement import order_payment
    if order.total <= 0:
        return False
    payment = order_payment(order, locked=True)
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return False
    return refundable_balance(payment) <= 0 or (partly and _unassigned_refund(payment))


def _unassigned_refund(payment):
    from apps.payments.models import Refund
    from apps.payments.refund_policy import refund_capture_keys
    rows = Refund.objects.filter(
        payment=payment, status__in=Refund.COUNTED_STATUSES, amended_by__isnull=True,
        capture_payment_key__in=refund_capture_keys(payment, None),
    ).prefetch_related("refund_cases__event_order_dues")
    return any(row.amount > sum(due.amount for case in row.refund_cases.all() for due in case.event_order_dues.all())
               for row in rows)


def owed_for(seat, payment):
    """The seat's share, less what was already returned or awaits a decision for it.

    What the order's other live places and its fee cost stays with them, so a refund made by
    hand for this place is not owed a second time out of somebody else's ticket.
    """
    from apps.payments.models import RefundCase
    from apps.payments.refund_policy import refundable_balance

    from .orders_settlement import place_share
    if payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return ZERO
    share = place_share(seat, payment)
    void = seat.order.seats.filter(status=EventOrderSeat.Status.VOID).select_related("order", "line__order")
    kept = payment.amount - share - sum((place_share(row, payment) for row in void), ZERO)
    waiting = RefundCase.objects.filter(
        payment=payment, status__in=RefundCase.ACTIVE_STATUSES, separate_capture=False,
    ).aggregate(total=Sum("due_amount"))["total"] or ZERO
    return max(min(share, refundable_balance(payment) - waiting - kept), ZERO)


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
