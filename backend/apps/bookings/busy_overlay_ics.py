"""Busy VEVENTs for personal booking feeds, only where unavailable time meets the reader's OWN booking.

A member's feed never describes a room they have not booked, nor anyone else's booking: it
adds an opaque block only where their own upcoming reservation overlaps time the room is out
(`Unavailable`) or the space is closed (`Space closed`). Public labels only (`busy_overlay`),
so no outage reason and no repair detail ever reaches a feed. DTSTAMP is derived from the
source row, never the clock.
"""

from django.utils import timezone
from django.utils.translation import gettext
from apps.bookings.constants import LIVE_BOOKING_STATUSES

LIMIT = 50


def busy_components(bookings):
    """VEVENTs (TRANSP:OPAQUE) for the unavailable parts of the next `LIMIT` live bookings in `bookings`."""
    from icalendar import Event

    from .busy_overlay import CLOSED, feed_blocks

    now = timezone.now()
    rows = bookings.filter(status__in=LIVE_BOOKING_STATUSES, ends_at__gt=now).select_related(
        "space__makerspace").order_by("starts_at", "pk")[:LIMIT]
    components = []
    for booking in rows:
        merged = {}
        for block in feed_blocks(booking.space, booking.starts_at, booking.ends_at):
            uid = f"busy-{booking.public_token}-{block['kind']}-{int(block['starts_at'].timestamp())}@spaceworks"
            if uid in merged:
                prior = merged[uid]
                block = {**block, "starts_at": min(prior["starts_at"], block["starts_at"]),
                         "ends_at": max(prior["ends_at"], block["ends_at"]),
                         "since": max((value for value in (prior["since"], block["since"]) if value), default=None)}
            merged[uid] = block
        for uid, block in merged.items():
            event = Event()
            event.add("uid", uid)
            # Stable: the later of the source row's start and the booking's last change, never
            # "now", so a calendar client does not see every poll as an update.
            stamp = max(value for value in (block["since"], booking.calendar_updated_at) if value)
            event.add("dtstamp", stamp)
            event.add("last-modified", stamp)
            event.add("dtstart", block["starts_at"])
            event.add("dtend", block["ends_at"])
            event.add("summary", gettext("Space closed") if block["kind"] == CLOSED else gettext("Unavailable"))
            event.add("transp", "OPAQUE")
            event.add("status", "CONFIRMED")
            components.append(event)
    return components
