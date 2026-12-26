"""Staff say which place of an order a refund is for, when it cannot be known (decision 2265).

Known without asking: the order sold one ticket and no add-on, the whole rest of the money goes back, or the refund
case already names its places. Everything else is refused with the places to choose from; an empty
choice says the money is for no place (an add-on, a gesture). The payments ledger calls this under
its payment row lock, before it writes the refund, and `name_places` right after.
"""

from decimal import Decimal
from types import SimpleNamespace

from django.utils.translation import gettext

from apps.audit.services import record

from .models import Event, EventOrder, EventOrderSeat

ZERO = Decimal("0")


def _choices(seats, payment, back):
    from apps.makerspaces.serializers_guest_passes import masked_email

    from .place_money import place_charged
    return [{"seat_id": seat.pk, "number": number, "ticket": seat.line.label, "status": seat.status,
             "attendee": masked_email(seat.attendee_email) if seat.attendee_email else "",
             "price": str(place_charged(seat, payment)[1]),
             "returned": str(back.of(seat.pk) - back.waiting.get(seat.pk, ZERO)),
             "waiting": str(back.waiting.get(seat.pk, ZERO))}
            for number, seat in enumerate(seats, 1)]


def _spread(amount, seats, payment, back):
    """Fill the chosen places up to what each still holds; what is left over belongs to none. A place
    holds what was charged for it, tax included."""
    from .place_money import place_charged
    parts = []
    for seat in seats:
        took = min(amount, max(place_charged(seat, payment)[1] - back.of(seat.pk), ZERO))
        if took > 0:
            parts.append((seat.pk, took))
            amount -= took
    return [*parts, (None, amount)] if amount > 0 else parts


def _refuse_waiting(payment, seat_ids, back):
    """Money that already waits for this place must not also go back directly: it would be paid twice."""
    from apps.payments.exceptions_refunds import RefundCaseConflict

    for seat_id in seat_ids:
        waiting = back.waiting.get(seat_id, ZERO)
        if waiting > 0:
            raise RefundCaseConflict(gettext(
                "A refund of %(amount)s for this place waits for a decision. Approve that one instead.")
                % {"amount": f"{waiting} {payment.currency.upper()}"},
                "refund_waiting_for_place", case_id=back.waiting_case[seat_id])


def _over(order, seats, case):
    """Nobody can take or keep a place of it any more, so nothing depends on the answer."""
    from apps.payments.refund_case_dues import case_dues

    return (order.status != EventOrder.Status.PAID or all(seat.status == EventOrderSeat.Status.VOID for seat in seats)
            or (order.event_id and order.event.status == Event.Status.CANCELLED)
            or (case is not None and any(due.seat_id is None for due in case_dues(case))))


def places_for(payment, amount, *, seat_ids=None, case=None, cancel_tickets=False):
    """`[(seat_id or None, amount), ...]` to keep with the refund; empty when the ledger already tells."""
    from apps.payments.exceptions_refunds import RefundCaseConflict, RefundNotAllowed
    from apps.payments.models import Payment
    from apps.payments.refund_policy import refundable_balance, unrefunded_balance
    from apps.payments.services_refund_cases import _active

    from .orders_returned import one_place_only, returned
    order = None
    if payment.subject_type == Payment.SubjectType.EVENT_ORDER and not (case is not None and case.separate_capture):
        order = EventOrder.objects.select_related("event").filter(
            pk=payment.subject_id, makerspace_id=payment.makerspace_id).first()
    seats = list(order.seats.select_related("order", "line__order").order_by("pk")) if order is not None else []
    if seat_ids and set(seat_ids) - {seat.pk for seat in seats}:
        raise RefundNotAllowed(gettext("Choose places of this order."), "refund_place_invalid")
    if not seats:
        return []
    closing = case
    if case is None and amount >= refundable_balance(payment):
        closing = _active(payment)  # this refund ends it, so its money does not wait any more (B25-r9 O2)
    back = returned(order, payment, without=getattr(closing, "pk", None))
    if seat_ids is not None:
        if case is None:
            _refuse_waiting(payment, seat_ids, back)
        return _spread(amount, [seat for seat in seats if seat.pk in seat_ids], payment, back)
    if case is not None and _named_by_case(order, payment, case) >= amount:
        return []
    if cancel_tickets or amount >= unrefunded_balance(payment) or one_place_only(order):
        return _spread(amount, seats, payment, back)
    if _over(order, seats, case):
        return []
    raise RefundCaseConflict(
        gettext("Choose which place of this order the money is for."), "refund_place_required",
        places=_choices(seats, payment, back))


def _named_by_case(order, payment, case):
    from apps.payments.models import Refund, RefundCase

    from .orders_returned import case_parts, named_places
    refunds = Refund.objects.filter(payment=payment).values_list("pk", "amends_id")
    cases = list(RefundCase.objects.filter(payment=payment, separate_capture=False).prefetch_related("event_order_dues"))
    parts = case_parts(case, names=named_places(payment), amends=dict(refunds), cases=cases, by_registration=dict(
        order.seats.filter(registration__isnull=False).values_list("registration_id", "pk")))
    return sum((part_amount for _seat, part_amount, _lowered in parts), ZERO)


def name_places(refund, parts, *, actor):
    """Keep the answer with the refund, one append-only row for each place."""
    payment = refund.payment
    for seat_id, amount, *mark in parts:
        record(actor, "payment.refund_place_named", makerspace=payment.makerspace, target=payment,
               meta={"payment_id": payment.pk, "refund_id": refund.pk, "seat_id": seat_id,
                     "amount": str(amount), "currency": refund.currency, "lowered": bool(mark and mark[0])})


def same_places(payment, refund, seat_ids):
    """Whether a repeated request names the places the first one named."""
    from .orders_returned import named_places
    if seat_ids is None:
        return True
    return set(seat_ids) >= {seat_id for seat_id, *_ in named_places(payment).get(refund.pk, []) if seat_id}


def name_from_case(refund, case, release, *, actor):
    """Keep the places of the case a refund was approved for, once the case points at a newer one.

    `release` is `(meta, when)` of that refund's release: what was added afterwards is not its money."""
    from apps.payments.models import Refund, RefundCase
    from apps.payments.refund_case_dues import case_dues

    from .orders_returned import case_parts, named_places
    payment = refund.payment
    names = named_places(payment)
    order = EventOrder.objects.filter(pk=payment.subject_id, makerspace_id=payment.makerspace_id).first()
    if refund.pk in names or order is None:
        return
    refunds = Refund.objects.filter(payment=payment).values_list("pk", "amends_id")
    cases = list(RefundCase.objects.filter(payment=payment, separate_capture=False).prefetch_related("event_order_dues"))
    meta, when = release
    shares = list((case.policy_snapshot or {}).get("shares", []))[:meta.get("shares")]
    dues = [due for due in case_dues(case, cases) if due.created_at <= when]
    then = SimpleNamespace(pk=case.pk, refund_id=None, policy_snapshot={"shares": shares},
                           event_order_dues=SimpleNamespace(all=lambda: dues))
    parts = case_parts(then, names=names, amends=dict(refunds), cases=cases, by_registration=dict(
        order.seats.filter(registration__isnull=False).values_list("registration_id", "pk")))
    rest, kept = refund.amount, []
    for seat_id, amount, lowered in parts:
        took = min(amount, rest)
        if took > 0:
            kept.append((seat_id, took, lowered))
            rest -= took
    name_places(refund, kept, actor=actor)
