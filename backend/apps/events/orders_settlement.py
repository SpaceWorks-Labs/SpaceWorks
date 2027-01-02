"""A paid order seats its people (release 2 L6, G27/G28).

Runs after the order's `Payment` settles (online capture, a staff receipt or a waiver,
dispatched post-commit by `payments.admission_settlement`) or at once for a free order.
Under the event write boundary it releases the hold, marks the order paid, turns the
buyer's own seat into the buyer's registration (when the event needs no extra form
answers; otherwise the buyer claims it like any attendee, and any other obstacle is kept on
the seat and retried, `orders_seating`) and emails every other named
seat its claim link.

A paid order that held no seats (`events.seat_holds` off, or its hold lapsed before the
money arrived) is seated only if there is still room. If not it becomes `unfulfilled`
and a staff-approved refund case is opened for the whole amount: money never goes back
on its own, and capacity is never oversold.
"""

from django.utils import timezone

from apps.audit.services import record

from .models import EventCheckoutHold, EventOrder, EventOrderSeat
from .orders_errors import OrderRefused
from .services_write_boundary import event_write
from apps.payments.constants import PAID_OR_WAIVED_PAYMENT_STATUSES, PAID_PAYMENT_STATUSES


def order_payment(order, *, locked=False):
    from apps.payments.models import Payment
    rows = Payment.objects.select_for_update() if locked else Payment.objects
    return rows.filter(makerspace_id=order.makerspace_id, subject_type=Payment.SubjectType.EVENT_ORDER,
                                  subject_id=order.pk).first()


def settle_paid_order(order_id):
    order = EventOrder.objects.select_related("event", "series").filter(pk=order_id).first()
    if order is None or order.status != EventOrder.Status.PENDING:
        return None
    if order.series_id:
        from .passes import settle_pass_order
        return settle_pass_order(order.series, actor=order.buyer, order_id=order.pk)
    return _settle_event(order.event, actor=order.buyer, order_id=order.pk)


@event_write(paid_settlement=True)
def _settle_event(event, *, actor, order_id):
    order = EventOrder.objects.select_for_update().filter(pk=order_id, event=event).first()
    return settle_locked(order, actor=actor) if order is not None else None


def _hold_live(order):
    hold = EventCheckoutHold.objects.select_for_update().filter(order=order).first()
    return hold, bool(hold and hold.released_at is None and hold.expires_at > timezone.now())


def release_hold(hold, reason):
    if hold is not None and hold.released_at is None:
        hold.released_at, hold.release_reason = timezone.now(), reason
        hold.save(update_fields=["released_at", "release_reason"])


def _room_for(order):
    from .capacity import registration_spots_left
    from .orders_quote import _require_room
    if order.kind == EventOrder.Kind.PASS:
        from .passes import passes_sold

        line = order.lines.select_related("pass_type").get(kind="pass")
        if line.pass_type.capacity and passes_sold(line.pass_type) + line.quantity > line.pass_type.capacity:
            return False
        for seat in order.seats.select_related("event"):
            left = registration_spots_left(seat.event, None)
            if left is not None and left < 1:
                return False
        return True
    rows = [(line.ticket_type, line.quantity, line.unit_amount)
            for line in order.lines.filter(kind="ticket").select_related("ticket_type")]
    try:
        _require_room(order.event, rows)
        return True
    except OrderRefused:
        return False


def _addons_in_stock(order):
    from collections import Counter

    from .addons import remaining

    quantities = Counter()
    lines = order.lines.filter(kind="addon").select_related("addon", "variant")
    for line in lines:
        quantities[line.addon, line.variant] += line.quantity
    for (addon, variant), quantity in quantities.items():
        left = remaining(addon, variant)
        if left is not None and quantity > left:
            return False
    return True


def settle_locked(order, *, actor):
    order = EventOrder.objects.select_for_update().get(pk=order.pk)
    if order.status != EventOrder.Status.PENDING:
        return order
    payment = order_payment(order, locked=True)
    if order.total > 0 and (payment is None or payment.status not in PAID_OR_WAIVED_PAYMENT_STATUSES):
        return order
    hold, live = _hold_live(order)
    release_hold(hold, EventCheckoutHold.Reason.PAID)
    if order.event_id and order.event.status == "cancelled":  # B02-F2: no seat to give, so the money is owed back
        return unfulfilled(order, payment, actor=actor)
    if order.kind == EventOrder.Kind.TYPE_CHANGE:
        from .orders_type_change import settle_type_change
        return settle_type_change(order, actor=actor)
    from django.db.models import Count
    legacy_duplicates = live and order.lines.filter(kind="ticket").values("ticket_type_id").annotate(
        line_count=Count("pk"),
    ).filter(line_count__gt=1).exists()
    if order.total > 0 and (not live or legacy_duplicates) and not _room_for(order):
        return unfulfilled(order, payment, actor=actor)
    if order.kind == EventOrder.Kind.TICKETS and not _addons_in_stock(order):
        return unfulfilled(order, payment, actor=actor)
    order.status, order.paid_at = EventOrder.Status.PAID, timezone.now()
    order.save(update_fields=["status", "paid_at"])
    record(actor, "event.order_paid", makerspace=order.makerspace, target=order,
           meta={"order_id": order.pk, "payment_id": getattr(payment, "pk", None), "total": str(order.total)})
    seat_people(order, actor=actor, payment=payment)
    from .notices_r2_l6 import order_notice
    order_notice(order, "order_confirmed")
    return order


def seat_people(order, *, actor, payment=None):
    from .orders_attendees import is_buyer_seat, send_invite
    from .orders_seating import fill_buyer_seat
    for seat in order.seats.select_related("order__buyer", "line__ticket_type", "event").order_by("pk"):
        if seat.status != EventOrderSeat.Status.UNCLAIMED:
            continue
        if is_buyer_seat(seat):
            # Anything that stops it is kept on the place, shown to buyer and desk, and retried (decision 2265).
            problem = fill_buyer_seat(seat, actor=actor)
            if problem == "already_registered":
                _void_duplicate_seat(seat, actor=actor, payment=payment)
            if problem in ("", "already_registered"):
                continue
        else:
            seat.seating_checked_at = timezone.now()
            seat.save(update_fields=["seating_checked_at"])
        send_invite(seat, actor=actor)


def place_share(seat, payment):
    """What one place of an order cost: its ticket line's share, or its part of a series pass."""
    from .orders_refunds import seat_share

    order, amount = seat.order, seat_share(seat)
    if order.kind == EventOrder.Kind.PASS:
        from decimal import ROUND_DOWN
        from apps.payments.money import quantize_money

        total = payment.amount if payment is not None else order.total
        count = order.seats.count()
        amount = quantize_money(total / count, order.currency, ROUND_DOWN)
        if not order.seats.filter(pk__gt=seat.pk).exists():
            amount = total - amount * (count - 1)
    return amount


def _void_duplicate_seat(seat, *, actor, payment, amount=None, given_back=False):
    """End one paid place nobody holds and open a staff-decided refund case for its share, or for `amount`."""
    from .models import EventOrderDue
    from .orders_refunds import open_order_due

    from .orders_money_back import owed_for
    from .place_money import place_charged, place_money

    # With the tax on top: the whole of what the place was charged goes back (B25-r9 F1).
    order, facts = seat.order, {}
    if payment is not None and payment.status in PAID_PAYMENT_STATUSES:
        amount = owed_for(seat, payment) if amount is None else amount
        unplaced = sum((charge.unknown for charge in place_money(seat=seat)), 0)
        facts = {"unplaced": str(unplaced)} if unplaced > 0 else {}
    elif amount is None:
        amount = place_charged(seat, payment)[1]
    seat.status, seat.voided_at = EventOrderSeat.Status.VOID, timezone.now()
    seat.seating_problem = ""
    seat.save(update_fields=["status", "voided_at", "seating_problem"])
    open_order_due(order, amount=amount, kind=EventOrderDue.Kind.UNFULFILLED, actor=actor,
                   reason_code="order_unfulfilled", seat=seat, event=seat.event, snapshot=facts)
    if amount <= 0 and facts and not given_back:  # nobody looked at it, so staff hear why nothing is offered
        from apps.payments.refund_step_notice import not_offered
        not_offered(payment, actor=actor)
    if given_back:
        record(actor, "event.order_seat_given_back", makerspace=order.makerspace, target=order,
               meta={"order_id": order.pk, "seat_id": seat.pk, "reason": "given_back", "amount": str(amount)})
    else:
        record(actor, "event.order_seat_unfulfilled", makerspace=order.makerspace, target=order,
               meta={"order_id": order.pk, "seat_id": seat.pk, "reason": "already_registered", "amount": str(amount)})


def unfulfilled(order, payment, *, actor):
    from .orders_codes import release_order_uses
    from .orders_refunds import open_order_due
    from .models import EventOrderDue
    order.status, order.closed_at = EventOrder.Status.UNFULFILLED, timezone.now()
    order.save(update_fields=["status", "closed_at"])
    release_order_uses(order, actor)
    order.seats.update(status=EventOrderSeat.Status.VOID, voided_at=timezone.now())
    record(actor, "event.order_unfulfilled", makerspace=order.makerspace, target=order,
           meta={"order_id": order.pk, "payment_id": getattr(payment, "pk", None)})
    if payment is not None and payment.status in PAID_PAYMENT_STATUSES:
        open_order_due(order, amount=payment.amount, kind=EventOrderDue.Kind.UNFULFILLED, actor=actor,
                       reason_code="order_unfulfilled")
    return order
