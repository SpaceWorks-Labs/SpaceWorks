"""Which bookings hold a room for a linked event, labelled for one viewer (decision 216).

Read-only. A booking belongs to an event when it is the event's retained decision booking, one
of its workshop machine links (P2-1, `EventMachineBookingLink`), or a replacement descending
from either (`Booking.replaces`, walked back at most `MAX_CHAIN` steps).
The event's title and status are shown only to a viewer who may see that event
(`event_authority.can(..., VIEW)`); anyone else gets the generic `reserved` label, so a
linked reservation never leaks an event the viewer cannot open. Bookings imports this
lazily, only while the events app is installed and the space's `events` module is on.
"""

from . import event_authority, event_permissions
from .booking_decision_replacement import MAX_CHAIN
from .models_booking_decision import EventBookingDecision
from .models_machine_booking_link import EventMachineBookingLink


def _roots(makerspace_id, booking_ids):
    """Map same-space bookings to their retained replacement roots."""
    from apps.bookings.models import Booking
    rows = Booking.objects.filter(space__makerspace_id=makerspace_id)
    roots = {pk: pk for pk in rows.filter(pk__in=booking_ids).values_list("pk", flat=True)}
    for _step in range(MAX_CHAIN):
        parents = dict(rows.filter(pk__in=set(roots.values()), replaces__space__makerspace_id=makerspace_id)
                       .values_list("pk", "replaces_id"))
        if not parents:
            break
        roots = {child: parents.get(root, root) for child, root in roots.items()}
    return roots


def linked_event_labels(actor, makerspace, booking_ids):
    """{booking_id: label} for the given bookings that hold a room for an event."""
    booking_ids = [pk for pk in booking_ids if pk]
    if not booking_ids:
        return {}
    roots = _roots(makerspace.pk, booking_ids)
    decisions = {row.booking_id: row.event for row in EventBookingDecision.objects.filter(
        makerspace_id=makerspace.pk, event__makerspace_id=makerspace.pk,
        booking_id__in=set(roots.values())).select_related("event__makerspace")}
    decisions.update({row.booking_id: row.event for row in EventMachineBookingLink.objects.filter(
        makerspace_id=makerspace.pk, event__makerspace_id=makerspace.pk, booking_id__in=set(roots.values()),
        unlinked_at__isnull=True).select_related("event__makerspace")})
    labels, visible = {}, {}
    for pk, root in roots.items():
        event = decisions.get(root)
        if event is None:
            continue
        if event.pk not in visible:
            visible[event.pk] = event_authority.can(actor, event, event_permissions.VIEW)
        labels[pk] = ({"kind": "event", "event_id": event.pk, "title": event.title, "event_status": event.status}
                      if visible[event.pk] else {"kind": "reserved"})
    return labels
