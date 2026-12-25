"""`bookings.room_outage`: a room was taken out of service over existing bookings (#93).

Through the notification pipeline, never a direct send to an account:

* each affected booker with an account gets their own envelope naming the room, the window
  and their own booking number -- nobody else's;
* the space's booking staff (and their rooms) get ONE summary per outage: the room and how
  many bookings fall inside it, never who made them. Staff then cancel or keep each one.

Account-less guest bookers keep the direct email in `notify.bookers_outage`. Every envelope is
re-checked at send: the outage must still be open, the booking still affected and still the
recipient's, Bookings on (plus the room repairs or maintenance switch, `EVENT_SOURCES`).
"""

from django.utils.translation import gettext, ngettext
from apps.hardware_requests.notifications_p2 import fanout, revision, safe_adapter
from apps.integrations.notification_links import local_link
from apps.makerspaces.local_time import to_local
from apps.makerspaces.platform import feature_enabled, module_enabled
from apps.makerspaces.servability import is_servable
from apps.operations.notifications_p2 import staff_link

SOURCE = "maintenance.room_outage"
EVENT = "room_outage"


def _on(space):
    return (is_servable(space) and module_enabled(space, "bookings")
            and feature_enabled(space, "bookings.room_maintenance"))


def _staff_version(outage):
    return revision("RoomOutage", outage.pk, "staff")


def _booker_version(outage, booking):
    return revision("RoomOutage", outage.pk, "booker", booking.pk)


def _back(outage):
    if outage.expected_back_at is None:
        return ""
    expected = to_local(outage.makerspace, outage.expected_back_at)
    return " " + gettext("It is expected back {time}.").format(time=f"{expected:%Y-%m-%d %H:%M %Z}")


@safe_adapter
def staff_notice(outage, bookings):
    space, room = outage.makerspace, outage.room
    if not _on(space):
        return None
    count = len(bookings)
    text = ngettext(
        "%(room)s is out of service.%(back)s %(count)s booking falls in this time. "
        "Review it in Bookings: cancel it or keep it.",
        "%(room)s is out of service.%(back)s %(count)s bookings fall in this time. "
        "Review each one in Bookings: cancel it or keep it.",
        count,
    ) % {"room": room.name, "back": _back(outage), "count": count}
    return fanout(space=space, feature="bookings", stream="bookings", event=EVENT, kind=SOURCE,
                  source=str(outage.pk), version=_staff_version(outage), subject=outage,
                  staff={"subject": (gettext("%(room)s is out of service") % {"room": room.name})[:200], "text": text, "html": "",
                         "link": staff_link(space, f"bookings?space={room.pk}")},
                  context={"outage_id": outage.pk, "space_id": room.pk}, staff_context={"space_id": room.pk})


@safe_adapter
def booker_notice(outage, booking):
    space, room = outage.makerspace, outage.room
    if not _on(space) or booking.member is None or booking.space_id != room.pk:
        return None
    text = gettext(
        "%(room)s at %(space)s is out of service.%(back)s\n\n"
        "Your booking #%(id)s falls in this time. The space will contact you about it."
    ) % {"room": room.name, "space": space.name, "back": _back(outage), "id": booking.pk}
    return fanout(space=space, feature="bookings", stream="bookings", event=EVENT, kind=SOURCE,
                  source=str(outage.pk), version=_booker_version(outage, booking), subject=booking,
                  owner=booking.member, own={"subject": (gettext("%(room)s is out of service") % {"room": room.name})[:200], "text": text,
                                             "html": "", "link": local_link(space, "member", "bookings")},
                  context={"outage_id": outage.pk, "booking_id": booking.pk, "space_id": room.pk})


def eligible(envelope):
    from apps.maintenance.models import RoomOutage
    from .room_outages import affected_bookings
    outage = RoomOutage.objects.select_related("makerspace").filter(
        pk=envelope.source_id, makerspace_id=envelope.makerspace_id, room__makerspace_id=envelope.makerspace_id,
        ended_at__isnull=True).first()
    if outage is None or envelope.event != EVENT or not _on(outage.makerspace):
        return False
    if envelope.audience == "staff":
        return envelope.revision == _staff_version(outage)
    if envelope.audience != "requester":
        return False
    booking = affected_bookings(outage).filter(pk=envelope.context.get("booking_id")).first()
    return bool(booking and booking.member_id == envelope.recipient_id
                and envelope.revision == _booker_version(outage, booking))


def register():
    from apps.integrations.notification_sources import NotificationSource, register_source
    register_source(SOURCE, NotificationSource(eligible))
