"""Round 30 shard 06 (decisions 627, 760, 1012): the combined member calendar and the linked-room outage notice, real function bodies.

* ``calendar_feed_combined.render_combined_calendar``  (persisted bookings world, New York space) a member's own booking stays in the feed while ``ends_at >= now - 90 days``: the cutoff is an ELAPSED
  duration (inclusive at the instant, one microsecond later it is gone), never 90 calendar days, so the spring / fall rows prove it across a DST change
* ``linked_outage_notices.notify_organizers``  (no database; the undecorated body ``__wrapped__``, collaborators that only render and fan out are doubles) the organizers are told only while the linked
  event ends STRICTLY after the outage started (``ends_at <= started_at`` is silent)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from icalendar import Calendar

from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NINETY = timedelta(days=90)


def combined(case, patch):
    from apps.accounts.models import User
    from apps.bookings.models import BookableSpace, Booking
    from apps.events.calendar_feed_combined import render_combined_calendar
    from apps.makerspaces.models import Makerspace
    from tests.events.ticketing_helpers import event_space
    from tests.return_helpers import make_member
    end = case.bounds[1]
    space = event_space("r30-" + uuid4().hex[:10])
    Makerspace.objects.filter(pk=space.pk).update(timezone="America/New_York", enabled_modules=sorted(set(space.enabled_modules) | {"bookings", "events"}))
    space.refresh_from_db()
    member = make_member("r30m-" + uuid4().hex[:8], space, membership_role="member", role=User.Role.REQUESTER)
    room = BookableSpace.objects.create(makerspace=space, name="Room", is_public=True)
    booking = Booking.objects.create(space=room, member=member, name="Ada", email="ada@example.test", phone="1", starts_at=end - timedelta(hours=1), ends_at=end)
    uid = f"booking-{booking.public_token}@spaceworks"
    for at, listed in ((end + NINETY - EDGE, True), (end + NINETY, True), (end + NINETY + EDGE, False)):
        freeze(patch, at)
        feed = Calendar.from_ical(render_combined_calendar(space, member))
        assert (uid in [str(row["UID"]) for row in feed.walk("VEVENT")]) is listed, (case.name, at)


def outage(case, patch):
    from apps.events import linked_outage_notices as module
    from apps.events.models import Event
    from apps.integrations import staff_notifications
    from apps.bookings import admission
    start = case.bounds[1]
    sent = []
    event = Event(pk=7, makerspace_id=1, title="Workshop", status=Event.Status.PUBLISHED)
    patch.setattr(module, "_on", lambda space: True)
    patch.setattr(admission, "room_outages_apply", lambda room: True)
    patch.setattr(module, "linked_event", lambda booking_id, makerspace_id: event)
    patch.setattr(module, "_copy", lambda outage, event, room: ("subject", "text"))
    patch.setattr(module, "body", lambda subject, text, link: "rendered")
    patch.setattr(module, "staff_link", lambda space, path: "link")
    patch.setattr(module, "_version", lambda outage, event: "v1")
    patch.setattr(module, "fanout", lambda **kwargs: sent.append(kwargs) or "fanned-out")
    patch.setattr(staff_notifications, "staff_user_ids_for_feature", lambda space, feature, event=None, *_rest: [])
    patch.setattr(module, "_grantees", lambda event, staff_ids: [])
    booking = NS(pk=3, space=NS(makerspace=NS(pk=1), name="Room"))
    blocked = NS(pk=9, started_at=start)
    notify = module.notify_organizers.__wrapped__
    for ends, told in ((start - EDGE, False), (start, False), (start + EDGE, True)):
        event.ends_at = ends
        del sent[:]
        assert (notify(booking, blocked) == "fanned-out") is told and bool(sent) is told, (case.name, ends)
    event.status = Event.Status.CANCELLED
    event.ends_at = start + EDGE
    del sent[:]
    assert notify(booking, blocked) is None and not sent, case.name


CASES = {
    key("events.calendar_feed_combined", "render_combined_calendar"): combined,
    key("events.linked_outage_notices", "notify_organizers"): outage,
}
DATABASE_CASES = {key("events.calendar_feed_combined", "render_combined_calendar")}
