"""What the buyer reads about the money of an ended place or an order that could not be seated (B25-r9 F6).

One state for each: `waiting` for the event team, `sent` to the provider, `paid`, `declined`, or None
when no refund was ever opened. The count is `orders_returned`, so a split case is followed.
"""

from decimal import Decimal

ZERO = Decimal("0")
STATES = ("waiting", "sent", "paid", "declined")


def _state(name, amount=None):
    return {"state": name, "amount": None if amount is None else str(amount)}


def place_state(seat_id, back, declined, *, alone=False):
    """`declined`: the places a declined case was about; `alone`: the order sold this ticket only."""
    waiting = back.waiting.get(seat_id, ZERO)
    if waiting > 0:
        return _state("waiting", waiting)
    # What only lowered the price of a kept ticket is not the money of the ended place.
    given = back.of(seat_id) - back.lowered(seat_id) + (back.unknown if alone else ZERO)
    if given > 0:
        return _state("sent" if back.on_way.get(seat_id, ZERO) > 0 else "paid", given)
    return _state("declined") if seat_id in declined else None


def order_state(cases, counted, *, on_way):
    """An order that could not be seated owes its whole charge, so every case and refund of it counts."""
    from apps.payments.models import RefundCase

    waiting = [case.due_amount or ZERO for case in cases if case.status in RefundCase.ACTIVE_STATUSES]
    if waiting:
        return _state("waiting", sum(waiting, ZERO))
    if counted > 0:
        return _state("sent" if on_way else "paid", counted)
    return _state("declined") if any(case.status == RefundCase.Status.DECLINED for case in cases) else None


def refund_states(order, payment):
    """`(state of the order, {seat_id: state})`. Only ended places and an unseated order are asked."""
    from apps.payments.constants import PAID_PAYMENT_STATUSES
    from apps.payments.models import Refund, RefundCase
    from apps.payments.refund_case_dues import case_dues

    from .orders_returned import one_place_only, returned

    unseated = order.status == order.Status.UNFULFILLED
    ended = [seat.pk for seat in order.seats.all() if seat.status == seat.Status.VOID]
    if not (unseated or ended) or payment is None or payment.status not in PAID_PAYMENT_STATUSES:
        return None, {}
    cases = list(RefundCase.objects.filter(payment=payment, separate_capture=False)
                 .prefetch_related("event_order_dues").order_by("pk"))
    whole = None
    if unseated:
        whole = order_state(cases, Refund.counted_total(payment), on_way=Refund.objects.filter(
            payment=payment, status=Refund.Status.PENDING, amended_by__isnull=True, capture_payment_key="").exists())
    if not ended:
        return whole, {}
    back, alone = returned(order, payment), one_place_only(order)
    declined = {due.seat_id for case in cases if case.status == RefundCase.Status.DECLINED
                for due in case_dues(case, cases)}
    return whole, {pk: place_state(pk, back, declined, alone=alone) for pk in ended}
