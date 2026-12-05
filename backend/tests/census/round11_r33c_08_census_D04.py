"""Round 33 lane C, shard 08 (decisions 627, 760, 1016): presence - the event hook window and the related-activity block on a plain-function port of ``tests/p2_presence`` ``lane``.

The ``lane`` pytest fixture body is ported into ``_lane`` (a presence + events + bookings space, a member, a space manager); sessions come from the real ``services.start_session`` and
tickets are ``EventCheckInEvent`` rows stamped by the clock the check-in was recorded at.

* ``event_attendance.event_attendance``  a live ticket opens presence only while ``starts_at <= now < ends_at`` (the end is exclusive) and the ticket was recorded within 60 s
  (``now - 60 s <= recorded_at <= now``, both INCLUSIVE)
* ``related.related_for``                a booking is shown once the person arrived: ``arrived_at <= now`` (inclusive) while the session is live, and ``departed_at >= session.started_at`` (inclusive)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, MINUTE = timedelta(hours=1), timedelta(minutes=1)


def _lane(patch):
    from types import SimpleNamespace
    from django.db import transaction
    from apps.accounts.models import User
    from apps.makerspaces.models import Makerspace, MakerspaceMembership, default_enabled_modules
    from tests.accounts.account_factories import grant_staff_role
    patch.setattr("apps.integrations.notification_outbox.enqueue", lambda *_: None)
    patch.setattr("apps.events.services.notify_event_lifecycle", lambda *_: None)
    suffix = uuid4().hex[:8]
    space = Makerspace.objects.create(name="Presence " + suffix, slug="r33c-p-" + suffix, timezone="America/New_York",
                                      enabled_modules=sorted(set(default_enabled_modules()) | {"presence", "membership", "events", "bookings", "notifications", "email"}),
                                      geofence_enabled=True, geofence_latitude=0, geofence_longitude=0, geofence_radius_m=100)
    space.enabled_features = sorted(set(space.enabled_features) | {"presence.geofence", "notifications.member_inbox"})
    space.save(update_fields=["enabled_features"])
    with transaction.atomic():
        owner = User.objects.create_user(username="owner-" + suffix, email=f"owner-{suffix}@example.test", display_name="Name owner",
                                         access_status="active", role="requester")
        MakerspaceMembership.objects.create(makerspace=space, user=owner, assigned_role=space.roles.get(slug="member"), role="custom", status="active")
        staff = User.objects.create_user(username="staff-" + suffix, email=f"staff-{suffix}@example.test", display_name="Name staff",
                                         access_status="active", role="space_manager")
        grant_staff_role(staff, space, role_slug="space_manager")
    return SimpleNamespace(space=space, owner=owner, staff=staff)


def attendance(invoke, case, patch):
    from apps.events.models import Event, EventCheckInEvent, EventRegistration
    lane = _lane(patch)
    end = case.bounds[1]

    def ticket(starts, ends, recorded):
        event = Event.objects.create(makerspace=lane.space, title="Workshop " + uuid4().hex[:5], status="published", is_public=True,
                                     starts_at=starts, ends_at=ends, created_by=lane.staff)
        registration = EventRegistration.objects.create(event=event, member=lane.owner, name="Ticket holder", email="ticket@example.test", status="attended")
        freeze(patch, recorded)  # recorded_at is stamped by the clock the check-in ran at
        EventCheckInEvent.objects.create(makerspace=lane.space, event=event, registration=registration, source="qr", attended_at=recorded, actor=lane.staff)
        return registration
    for now, live in ((end - EDGE, True), (end, False)):  # the event window: a ticket recorded 30 s before the probe, the event ends at `end`
        registration = ticket(end - 2 * HOUR, end, now - 30 * timedelta(seconds=1))
        freeze(patch, now)
        got = invoke(registration)
        assert (got is not None) is live, (case.name, "event end", now, got)
    for age, live in ((60 * timedelta(seconds=1), True), (60 * timedelta(seconds=1) + EDGE, False)):  # the freshness window
        registration = ticket(end - 2 * HOUR, end + 2 * HOUR, end)
        freeze(patch, end + age)
        got = invoke(registration)
        assert (got is not None) is live, (case.name, "ticket age", age, got)


def related(invoke, case, patch):
    from apps.bookings.models import BookableSpace, Booking
    from apps.presence import services
    from apps.presence.models import PresenceSession
    lane = _lane(patch)
    end = case.bounds[1]
    room = BookableSpace.objects.create(makerspace=lane.space, name="Room " + uuid4().hex[:4], approval_mode="instant")
    session = services.start_session(lane.owner, lane.space, 60, latitude=0, longitude=0)
    PresenceSession.objects.filter(pk=session.pk).update(started_at=end - 2 * HOUR)
    session = PresenceSession.objects.get(pk=session.pk)
    booking = Booking.objects.create(space=room, member=lane.owner, name="Ada", email="ada@example.test", phone="1", starts_at=end - HOUR, ends_at=end + HOUR,
                                     status="confirmed")
    Booking.objects.filter(pk=booking.pk).update(arrived_at=end)
    for now, shown in ((end - EDGE, False), (end, True), (end + EDGE, True)):  # a live session reads the clock as its window end
        freeze(patch, now)
        block = invoke(lane.staff, lane.space, session)["booking"]
        assert (block is not None and block["booking_id"] == booking.pk) is shown, (case.name, "arrived", now, block)
    ended = end + 10 * HOUR
    PresenceSession.objects.filter(pk=session.pk).update(ended_at=ended)
    session = PresenceSession.objects.get(pk=session.pk)
    freeze(patch, ended)
    for departed, shown in ((session.started_at - EDGE, False), (session.started_at, True)):
        Booking.objects.filter(pk=booking.pk).update(departed_at=departed)
        block = invoke(lane.staff, lane.space, session)["booking"]
        assert (block is not None) is shown, (case.name, "departed", departed, block)


_K = (("presence.event_attendance", "event_attendance", attendance), ("presence.related", "related_for", related))
CASES = {key(module, name): callable_case(key(module, name), fn) for module, name, fn in _K}
DATABASE_CASES = set(CASES)
