"""Ticket-type change (release 2 L6, G32), when the organiser allows it.

The new type must be on sale to the holder with a place left. The difference is worked
out against what the holder actually paid (`orders_pricing.paid_ticket_price`):

* dearer: a new order of kind `type_change` for the difference, with its own checkout;
  the switch happens when it is paid (and only if the new type still has room);
* cheaper: the switch happens now and the difference opens a staff-approved refund case
  on the original charge (never money on its own);
* the same price: the switch happens now.
"""

from decimal import Decimal

from django.utils import timezone
from django.utils.translation import gettext

from apps.audit.services import record

from .capacity import ticket_spots_left
from .models import EventCommandReceipt, EventOrder, EventOrderDue, EventOrderLine, EventRegistration
from .orders_errors import OrderRefused
from .programme.commands import fingerprint
from .services_write_boundary import event_write


def new_price(event, member, ticket):
    from .service_payments import member_price
    price, _saving = member_price(event, member, Decimal(ticket.amount), ticket)
    return Decimal(price)


def _target(event, member, ticket_type_id, current):
    from .ticketing import available_ticket_types
    ticket = available_ticket_types(event, member).filter(pk=ticket_type_id).exclude(pk=current).first()
    if ticket is None or ticket.pricing_mode != "fixed" or ticket.seats_per_ticket != 1:
        raise OrderRefused("type_change_not_allowed", gettext("That ticket type is not available to change to."))
    # A type change keeps the holder\'s existing event place.
    left = ticket_spots_left(event, ticket)
    if left is not None and left < 1:
        raise OrderRefused("sold_out", gettext("That ticket type has sold out."))
    return ticket


def pending_change(registration):
    return EventOrder.objects.filter(source_registration=registration, event=registration.event,
        makerspace_id=registration.event.makerspace_id, kind=EventOrder.Kind.TYPE_CHANGE,
        status=EventOrder.Status.PENDING).first()


def change_quote(row, actor, ticket_type_id):
    from apps.payments.pricing.quotes import Quote, line
    from apps.payments.pricing.rates import RateCard
    from apps.payments.availability import charge_tracking_enabled
    from .orders_pricing import paid_ticket_price
    from .orders_quote import TYPE_CHANGE
    if row.is_crew:
        raise OrderRefused("type_change_not_allowed", gettext("That ticket type is not available to change to."))
    event = row.event
    ticket = _target(event, actor, ticket_type_id, row.ticket_type_id)
    paid, payment = paid_ticket_price(row)
    if payment is not None and payment.status == "pending":
        raise OrderRefused("payment_settlement_pending", gettext("Pay for the current ticket before changing its type."))
    currency = RateCard(event.makerspace, "events").currency
    if payment is not None and payment.currency.casefold() != currency.casefold():
        raise OrderRefused("type_change_not_allowed", gettext("That ticket type is not available to change to."))
    difference = new_price(event, actor, ticket) - paid
    if difference > 0 and not charge_tracking_enabled(event.makerspace, "events"):
        # #184: with event charges off a dearer type costs nothing more, so the switch is
        # immediate; a cheaper switch still refunds money that was really collected.
        difference = Decimal("0")
    item = line(TYPE_CHANGE, currency=currency, quantity=1, unit_amount=max(difference, Decimal("0")),
                rate_source="item", target={"type": "event", "id": event.pk, "label": event.title},
                detail={"from_ticket_type_id": row.ticket_type_id, "ticket_type_id": ticket.pk,
                        "difference": str(difference)})
    return Quote(domain="events", currency=currency, lines=(item,), mode="paid"), difference, ticket, payment


@event_write
def change_type(registration, *, actor, ticket_type_id, digest=None, operation_id=None):
    from apps.payments.pricing import verify_digest
    from .orders_checkout import _payment, _schedule_checkout
    from .orders_settlement import order_payment
    from .transfers import require_transfers
    row = registration  # event_write holds the registration and event locks
    if row.member_id != actor.pk:
        raise OrderRefused("type_change_not_allowed", gettext("Only the ticket holder can change it."))
    event = row.event
    request_sha = fingerprint({"command": "type_change", "registration": row.pk, "ticket_type": ticket_type_id,
                               "digest": digest})

    def result(order=None, payment=None, status=None):
        status = status or ("payment_required" if order else "changed")
        if operation_id:
            EventCommandReceipt.objects.create(event=event, actor=actor, operation_uuid=operation_id,
                request_sha256=request_sha, response_reference={"order_id": order.pk if order else None, "status": status})
        return {"status": status, "order": order, "payment": payment, "registration": row}

    if operation_id:
        receipt = EventCommandReceipt.objects.filter(event=event, actor=actor, operation_uuid=operation_id).first()
        if receipt:
            if receipt.request_sha256 != request_sha:
                raise OrderRefused("idempotency_conflict", gettext("This operation ID was already used."))
            order = EventOrder.objects.filter(event=event, buyer=actor, source_registration=row,
                pk=receipt.response_reference["order_id"]).first()
            return {"status": receipt.response_reference["status"], "order": order,
                    "payment": order_payment(order) if order else None, "registration": row}
    require_transfers(row, flag="type_changes_allowed")
    pending = pending_change(row)
    if pending:
        if pending.buyer_id == actor.pk and pending.target_ticket_type_id == ticket_type_id:
            return result(pending, order_payment(pending))
        raise OrderRefused("type_change_pending", gettext("A ticket change is already awaiting payment."))
    quote, difference, ticket, payment = change_quote(row, actor, ticket_type_id)
    verify_digest(quote, digest)
    if quote.total > 0:
        order = EventOrder.objects.create(
            makerspace=event.makerspace, event=event, buyer=actor, kind=EventOrder.Kind.TYPE_CHANGE,
            currency=quote.currency, subtotal=quote.subtotal, total=quote.total, digest=quote.digest,
            pricing_snapshot=quote.to_snapshot(), source_registration=row, target_ticket_type=ticket)
        EventOrderLine.objects.create(order=order, kind=EventOrderLine.Kind.TYPE_CHANGE, ticket_type=ticket,
                                      label=f"Change to {ticket.name}", quantity=1, unit_amount=quote.lines[0].unit_amount,
                                      line_total=quote.lines[0].net)
        record(actor, "event.order_created", makerspace=event.makerspace, target=order,
               meta={"order_id": order.pk, "kind": "type_change", "registration_id": row.pk,
                     "before": row.ticket_type_id, "after": ticket.pk, "amount": str(order.total),
                     "difference": str(difference), "currency": order.currency, "proposed": True,
                     "total": str(order.total)})
        payment = _payment(order, actor)
        _schedule_checkout(payment)
        return result(order, payment)
    refund_due = difference < 0 and payment is not None
    switch(row, ticket, actor=actor, amount=difference if refund_due else quote.total,
           difference=difference, currency=payment.currency if refund_due else quote.currency)
    if refund_due:
        refund_difference(row, payment, -difference, actor=actor)
    return result()


def switch(row, ticket, *, actor, amount, difference, currency, order=None):
    from .services_calendar import calendar_registration_changed
    old = row.ticket_type_id
    row.ticket_type, row.version = ticket, row.version + 1
    row.save(update_fields=["ticket_type", "version"])
    calendar_registration_changed(row)
    record(actor, "event.ticket_type_changed", makerspace=row.event.makerspace, target=row,
           meta={"registration_id": row.pk, "from_ticket_type_id": old, "ticket_type_id": ticket.pk,
                 "order_id": getattr(order, "pk", None), "before": old, "after": ticket.pk,
                 "amount": str(amount), "difference": str(difference), "currency": currency, "proposed": False})


def refund_difference(row, payment, amount, *, actor):
    from apps.payments.services_refund_partial import add_due_share
    from .orders_refunds import open_order_due
    seat = getattr(row, "order_seat", None)
    if seat is not None and payment.subject_type == "event_order":
        return open_order_due(seat.order, amount=amount, kind=EventOrderDue.Kind.TYPE_CHANGE, actor=actor,
                              reason_code="ticket_type_changed", seat=seat)
    return add_due_share(payment, amount=amount, reason_code="ticket_type_changed", actor=actor,
                         snapshot={"registration_id": row.pk})


def settle_type_change(order, *, actor):
    """A paid type-change order switches the ticket, or is unfulfilled if the type filled up."""
    from .orders_settlement import order_payment, unfulfilled
    row = EventRegistration.objects.select_for_update().filter(
        pk=order.source_registration_id, event_id=order.event_id, is_crew=False,
    ).first()
    ticket = order.target_ticket_type
    left = ticket_spots_left(order.event, ticket) if ticket else 0
    if (row is None or ticket is None or row.status != EventRegistration.Status.REGISTERED
            or row.member_id != order.buyer_id or row.ticket_type_id == ticket.pk or (left is not None and left < 1)):
        return unfulfilled(order, order_payment(order), actor=actor)
    order.status, order.paid_at = EventOrder.Status.PAID, timezone.now()
    order.save(update_fields=["status", "paid_at"])
    lines = order.pricing_snapshot.get("lines") or [{}]
    difference = lines[0].get("detail", {}).get("difference", order.total)
    switch(row, ticket, actor=actor, amount=order.total, difference=difference, currency=order.currency, order=order)
    from .notices_r2_l6 import order_notice
    order_notice(order, "ticket_type_changed")
    return order
