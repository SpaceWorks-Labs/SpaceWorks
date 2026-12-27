"""The second attempt at refund steps of events that failed after their commit, or never ran.

A cancelled place, a cancelled event and a rejected registration open their refund cases after the
commit, so an error or a stopped worker there loses the step. Each row found here still carries the
mark of an unfinished step: a place that is not void, a paid order without its due. The step itself
runs again under the event's lock and reads the state again, so a person or a second sweep that was
faster leaves it nothing to do. `payments.refund_case_sweeper` calls this once per space.
"""

from django.db.models import OuterRef, Q, Subquery

from apps.audit.models import AuditLog
from apps.payments.constants import PAID_PAYMENT_STATUSES
from apps.payments.models import Payment, RefundCase
from apps.tenant_migration.space_history import here_since

from .models import Event, EventOrder, EventOrderDue, EventOrderSeat, EventRegistration

SUBJECT = Payment.SubjectType


def rejected_at(space, since):
    """`{registration id: when}` for registrations staff rejected; the row keeps no time for it."""
    found = {}
    for pk, when in AuditLog.objects.filter(
            makerspace=space, action="event.registration_rejected", created_at__gte=since,
    ).order_by("created_at", "pk").values_list("meta__registration_id", "created_at"):
        found[pk] = when
    return found


def places(space, *, since, rejected):
    """Places of paid ticket orders whose holder was cancelled or rejected and that never ended. A
    cancelled event pays back whole orders instead."""
    rows = EventOrderSeat.objects.filter(
        makerspace=space, order__status=EventOrder.Status.PAID, line__kind="ticket", registration__isnull=False,
    ).exclude(status=EventOrderSeat.Status.VOID).exclude(event__status=Event.Status.CANCELLED).filter(
        Q(registration__status=EventRegistration.Status.CANCELLED, registration__cancelled_at__gte=since)
        | Q(registration__status=EventRegistration.Status.REJECTED, registration__in=list(rejected)))
    for seat in rows.select_related("event", "order").order_by("pk"):
        yield seat.event, {"registration_id": seat.registration_id,
                           "ended_at": rejected.get(seat.registration_id)}, (SUBJECT.EVENT_ORDER, seat.order_id)


def cancelled_events(space, *, since):
    """An event keeps no time of its cancellation. In a space that was moved here or restored a later change of the
    event must not make an old cancellation look new, so there the log has to say that it happened since."""
    rows = Event.objects.filter(makerspace=space, status=Event.Status.CANCELLED, updated_at__gte=since)
    here = here_since(space)
    if here is None:
        return rows
    return rows.filter(pk__in=[int(pk) for pk in AuditLog.objects.filter(
        makerspace=space, action="event.cancelled", target_type=Event._meta.label_lower,
        created_at__gte=max(since, here)).values_list("target_id", flat=True)])


def orders(space, *, since):
    """Orders of cancelled events that are still open, or paid and without the event's due."""
    rows = EventOrder.objects.filter(event__in=cancelled_events(space, since=since)).filter(
        Q(status=EventOrder.Status.PENDING)
        | Q(status=EventOrder.Status.PAID, total__gt=0) & ~Q(dues__kind=EventOrderDue.Kind.EVENT_CANCELLED))
    for order in rows.select_related("event").order_by("pk"):
        yield order.event, {"order_id": order.pk}, (SUBJECT.EVENT_ORDER, order.pk)


def passes(space, *, since):
    """Cancelled events that still hold places of a series pass. One pass stands for all in a notice."""
    held = EventOrderSeat.objects.filter(
        event=OuterRef("pk"), order__kind=EventOrder.Kind.PASS, order__status=EventOrder.Status.PAID,
    ).exclude(status=EventOrderSeat.Status.VOID).order_by("pk")
    for event in cancelled_events(space, since=since).annotate(
            pass_order=Subquery(held.values("order_id")[:1])).filter(pass_order__isnull=False).order_by("pk"):
        yield event, {}, (SUBJECT.EVENT_ORDER, event.pass_order)


def order_steps(space, *, since):
    """`(subject, work)` for every unfinished step of an order."""
    rejected = rejected_at(space, since)
    for found in (places(space, since=since, rejected=rejected), orders(space, since=since), passes(space, since=since)):
        for event, step, subject in found:
            yield subject, lambda event=event, step=step: _repeat(event, step)


def _repeat(event, step):
    from apps.payments.refund_case_money import free_to_give

    from .orders_refunds import refund_step
    from .orders_settlement import order_payment

    if "order_id" in step:
        order = EventOrder.objects.get(pk=step["order_id"])
        payment = order_payment(order) if order.status == EventOrder.Status.PAID else None
        if order.status == EventOrder.Status.PAID and (
                payment is None or payment.status not in PAID_PAYMENT_STATUSES or free_to_give(payment) <= 0):
            return None  # nothing is left to offer; the order keeps no mark of that
    return refund_step(event, None, **step)


def programme_steps(space, *, since):
    """Entry fees, team charges and deposits still open or paid and not owed back: of cancelled events, and the rest
    of `charge_sweep`."""
    from .charge_sweep import missed_steps
    from .programme_charges import CLOSE_ACTIONS, cancelled_event_charges, close_charge

    yield from missed_steps(space, since=since)
    for event in cancelled_events(space, since=since).select_related("makerspace").order_by("pk"):
        rows = cancelled_event_charges(event)
        payments = Payment.objects.filter(pk__in=[row[0] for row in rows]).prefetch_related("refund_cases").in_bulk()
        for payment_id, subject_type, subject_id in rows:
            if payments[payment_id].status in PAID_PAYMENT_STATUSES and not _owes(payments[payment_id]):
                continue
            yield (subject_type, subject_id), lambda event=event, row=(payment_id, subject_type, subject_id): close_charge(
                event=event, subject_type=row[1], subject_id=row[2], actor=None, payment_id=row[0],
                reason_code=RefundCase.ReasonCode.EVENT_CANCELLED, audit_action=CLOSE_ACTIONS[row[1]],
                may_close=Event.objects.filter(pk=event.pk, status=Event.Status.CANCELLED).exists)


def _owes(payment):
    from apps.payments.refund_case_money import cancellation_assessed, free_to_give

    return not cancellation_assessed(payment) and free_to_give(payment) > 0
