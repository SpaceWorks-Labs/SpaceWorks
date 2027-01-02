"""Live event fields a badge prints (EVENT-DESIGNS, decision 999): date, time, venue, ticket type, seat, zone.

Computed only for the tags the resolved design really prints, so an existing badge that prints none of them
costs nothing and renders exactly as before. Dates and times use ONE clock with the ticket (decision 1002): the
EVENT's timezone, falling back to the space's when the event has none or an unknown one, so a 23:30 local event
is that evening's event, not the next UTC day's. Nothing here is sensitive; every value
is something the attendee already sees on their own ticket. A failed lookup prints an empty value, never an
error, because a badge must still print at the desk.
"""
import logging

from zoneinfo import ZoneInfo
from apps.events.constants import BADGE_FIELD_VALUE_MAX_LENGTH


logger = logging.getLogger(__name__)

LIVE_TAGS = ("date", "time", "venue", "ticket_type", "seat", "zone")


def event_clock(event):
    """The ZoneInfo event artifacts print in: the event's own, else the space's."""
    try:
        return ZoneInfo(event.timezone_name)
    except Exception:  # empty or unknown name
        return ZoneInfo(event.makerspace.timezone)


def _local(event, moment):
    return moment.astimezone(event_clock(event))


def _seat(registration):
    """`1 of 3`: this seat's place among the live seats of the order that bought it ("" when there is no order)."""
    seat = getattr(registration, "order_seat", None)
    if seat is None:
        return ""
    from .models_orders import EventOrderSeat
    ids = list(EventOrderSeat.objects.filter(order_id=seat.order_id).exclude(status="void")
               .order_by("pk").values_list("pk", flat=True))
    return f"{ids.index(seat.pk) + 1} of {len(ids)}" if seat.pk in ids else ""


def _zone(event, registration):
    """The zone of the person's next approved volunteer shift ("" for an attendee with no shift)."""
    if not registration.member_id:
        return ""
    from .contributions.models_shifts import EventShiftSignup
    row = (EventShiftSignup.objects.filter(event=event, member_id=registration.member_id, state="approved")
           .exclude(shift__zone="").select_related("shift").order_by("shift__starts_at", "pk").first())
    return row.shift.zone if row else ""


def live_values(event, registration, tags):
    """{tag: text} for the live tags in `tags`; {} when the design prints none."""
    wanted = set(tags) & set(LIVE_TAGS)
    if not wanted:
        return {}
    values = {}
    try:
        if "date" in wanted:
            start = _local(event, event.starts_at)
            values["date"] = f"{start.day} {start:%b %Y}"
        if "time" in wanted:
            start, end = _local(event, event.starts_at), _local(event, event.ends_at)
            values["time"] = f"{start:%H:%M} – {end:%H:%M}"
        if "venue" in wanted:
            values["venue"] = (event.location or event.venue_address or "")[:BADGE_FIELD_VALUE_MAX_LENGTH]
        if "ticket_type" in wanted:
            values["ticket_type"] = registration.ticket_type.name[:BADGE_FIELD_VALUE_MAX_LENGTH] if registration.ticket_type_id else ""
        if "seat" in wanted:
            values["seat"] = _seat(registration)
        if "zone" in wanted:
            values["zone"] = _zone(event, registration)[:BADGE_FIELD_VALUE_MAX_LENGTH]
    except Exception:  # a badge prints even when one lookup fails; the field is left empty
        logger.warning("badge_live_fields_failed", extra={"event_id": event.pk, "registration_id": registration.pk})
    return values
