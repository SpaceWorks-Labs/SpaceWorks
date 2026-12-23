"""Narrow an already-visible refund-case queryset by the queue's filters (persona-fx-events F10).

`rows` must come from `refund_case_access.visible_cases`: these filters only narrow what the actor
may already read, never widen it. `event_id` follows each case's subject -- a paid registration of
the event, a ticket order for the event, or an order share (`EventOrderDue`) raised for the event,
which is how a series pass's cancelled occurrence is tied to it.
"""

from django.apps import apps
from django.db.models import Q

from apps.payments.models import Payment

PLAIN_FILTERS = ("status", "area", "kind")
# Charges whose subject_id is an EventRegistration pk (a paid registration, a hack-money deposit).
REGISTRATION_SUBJECTS = (Payment.SubjectType.EVENT_REGISTRATION, Payment.SubjectType.EVENT_DEPOSIT)


def for_event(rows, makerspace_id, event_id):
    if not apps.is_installed("apps.events"):
        return rows.none()
    from apps.events.models import EventOrder, EventOrderDue, EventRegistration

    registrations = EventRegistration.objects.filter(event_id=event_id, event__makerspace_id=makerspace_id)
    orders = EventOrder.objects.filter(event_id=event_id, makerspace_id=makerspace_id)
    shares = EventOrderDue.objects.filter(event_id=event_id, makerspace_id=makerspace_id, refund_case__isnull=False)
    return rows.filter(
        Q(payment__subject_type__in=REGISTRATION_SUBJECTS, payment__subject_id__in=registrations.values("pk"))
        | Q(payment__subject_type=Payment.SubjectType.EVENT_ORDER, payment__subject_id__in=orders.values("pk"))
        | Q(pk__in=shares.values("refund_case_id"))
    )


def filter_cases(rows, makerspace_id, filters):
    """Apply validated `RefundCaseFilterSerializer` data to a visible queryset."""
    rows = rows.filter(**{key: filters[key] for key in PLAIN_FILTERS if key in filters})
    if filters.get("event_id") is not None:
        rows = for_event(rows, makerspace_id, filters["event_id"])
    return rows
