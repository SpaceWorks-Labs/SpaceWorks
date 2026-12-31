"""Round 11, lane ``ad2``, shard 3: bookings - buffers, occupancy, notices, departure window, rejection stamp.

A persisted room and confirmed bookings sit around the New York scenario's next local midnight (``end``). Buffers,
the 5-minute restore window and the 30-minute / 48-hour departure windows are ELAPSED durations (never calendar
days), so a DST change inside the span moves nothing; the proofs assert the touching instant is allowed and one
microsecond inside it is refused. Expected values are literals. ``get_restore_until`` runs on plain objects (no
database); every other entry is a ``DATABASE_CASES`` world.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_ad2_world_census_D04 import (
    DAY, EDGE, bookable, booking, edges, freeze, member_membership, mk_world, register, seed_world, stamp,
)

BUFFERS = {"buffer_before_minutes": 10, "buffer_after_minutes": 20}
GAP = timedelta(minutes=30)  # both buffers: the distance two bookings must keep


def overlap(case, patch):
    from apps.bookings.models import Booking

    world, end = seed_world(case.now), case.bounds[1]
    room = bookable(world, **BUFFERS)
    held = booking(room, end - timedelta(hours=1), end)
    pending = booking(room, end + timedelta(hours=5), end + timedelta(hours=6), status="pending")
    hour = timedelta(hours=1)
    for starts, ends, want in ((end + GAP, end + GAP + hour, False),           # touching the summed buffers is free
                               (end + GAP - EDGE, end + GAP + hour, True),     # one microsecond inside is a clash
                               (end - 2 * hour - GAP, end - hour - GAP, False),
                               (end - 2 * hour - GAP, end - hour - GAP + EDGE, True)):
        yield (room, starts, ends), {}, want, None
    yield (room, end + GAP - EDGE, end + GAP + hour), {"exclude": held.pk}, False, None  # a booking never blocks itself
    yield (room, pending.starts_at, pending.ends_at), {}, False, None  # a pending booking occupies nothing
    assert Booking.objects.count() == 2


def occupancy(case, patch):
    world, end = seed_world(case.now), case.bounds[1]
    room = bookable(world, **BUFFERS)
    held = booking(room, end - timedelta(hours=1), end)
    hour, after, before = timedelta(hours=1), timedelta(minutes=20), timedelta(minutes=10)
    for starts, ends, want in ((end + after, end + after + hour, []),            # after-buffer ends exactly here
                               (end + after - EDGE, end + after + hour, [held.pk]),
                               (end - 3 * hour, end - hour - before, []),         # before-buffer starts exactly here
                               (end - 3 * hour, end - hour - before + EDGE, [held.pk])):
        yield (room, starts, ends), {}, want, lambda rows: [row.pk for row in rows]


def buffer_change(case, patch):
    from rest_framework.exceptions import ValidationError

    world, end = seed_world(case.now), case.bounds[1]
    room = bookable(world)
    booking(room, end - timedelta(hours=1), end)
    booking(room, end, end + timedelta(hours=1))
    room.buffer_after_minutes = 30  # the proposed policy: not saved, only validated
    yield (room,), {"now": end + GAP - EDGE}, ValidationError, None  # the first booking still counts: 30 min buffer clashes
    yield (room,), {"now": end + GAP}, None, None  # its after-buffer has ended exactly: only the second one is read


def notice_world(case):
    mk = mk_world(case)
    return mk, bookable(mk.base, approval_mode="instant"), member_membership(mk)


def notices(case, patch):
    from apps.bookings.member_notices import RECENT
    from apps.bookings.services_departure import MEMBER_GRACE_AFTER_END as GRACE

    mk, room, membership = notice_world(case)
    end = case.bounds[1]
    booking(room, end - timedelta(hours=2), end, member=mk.member)
    declined = booking(room, end + DAY, end + DAY + timedelta(hours=1), status="rejected", member=mk.member)
    old = end - 100 * DAY
    stamp(declined, calendar_updated_at=old)
    events = lambda feed: [item["event"] for item in feed]  # noqa: E731
    for now, want in ((end - EDGE, []), (end, ["booking_checkout_due"]),          # due once the booking has ended
                      (end + GRACE, ["booking_checkout_due"]), (end + GRACE + EDGE, [])):  # 48 elapsed hours, inclusive
        yield (membership, now), {}, want, events
    for now, want in ((old + RECENT, ["booking_rejected"]), (old + RECENT + EDGE, [])):  # 14 elapsed days, inclusive
        yield (membership, now), {}, want, events


def terms(case, patch):
    mk, (start, end) = mk_world(case), case.bounds
    for at, want in ((start - EDGE, []), (start, [mk.term.pk]), (end - EDGE, [mk.term.pk]), (end, [])):
        yield (mk.space, mk.member, at), {}, want, lambda rows: [term.pk for term in rows]
    yield (mk.space, mk.actor, start), {}, [], lambda rows: [term.pk for term in rows]  # another person never matches


def departure(case, patch):
    from datetime import timedelta
    from apps.bookings.services_departure import EARLIEST_BEFORE_START, MEMBER_GRACE_AFTER_END
    assert EARLIEST_BEFORE_START == timedelta(minutes=30)  # the length itself: a changed number fails
    assert MEMBER_GRACE_AFTER_END == timedelta(days=2)  # the length itself: a changed number fails
    from apps.bookings.exceptions import BookingInvalidTransition
    from apps.bookings.models_departure import BookingDepartureEvent, DepartureOutcome, DepartureSource
    from apps.bookings.services_departure import EARLIEST_BEFORE_START, MEMBER_GRACE_AFTER_END

    mk, end = mk_world(case), case.bounds[1]
    room = bookable(mk.base)
    freeze(patch, end)
    kwargs = {"actor": mk.actor, "outcome": DepartureOutcome.ALL_GOOD, "source": DepartureSource.MEMBER}
    hour = timedelta(hours=1)
    for starts, ends, want in ((end - MEMBER_GRACE_AFTER_END - hour, end - MEMBER_GRACE_AFTER_END, end),
                               (end - MEMBER_GRACE_AFTER_END - hour, end - MEMBER_GRACE_AFTER_END - EDGE,
                                BookingInvalidTransition),  # 48 ELAPSED hours: DST never stretches the window
                               (end + EARLIEST_BEFORE_START, end + EARLIEST_BEFORE_START + hour, end),
                               (end + EARLIEST_BEFORE_START + EDGE, end + EARLIEST_BEFORE_START + hour,
                                BookingInvalidTransition)):
        row = booking(room, starts, ends, member=mk.actor)
        yield (row,), kwargs, want, lambda done: done.departed_at
    assert BookingDepartureEvent.objects.count() == 2  # only the two admitted check-outs wrote an event


def rejection(case, patch):
    from apps.bookings import notifications

    mk, end = mk_world(case), case.bounds[1]
    room = bookable(mk.base)
    patch.setattr(notifications, "notify_booking_status", lambda *args, **kwargs: None)
    for at in edges(case):
        row = booking(room, end + DAY, end + DAY + timedelta(hours=1), status="pending", member=mk.member)
        freeze(patch, at)
        yield (row,), {"actor": mk.actor, "reason": "census reason"}, ("rejected", at, "census reason"), \
            lambda done: (done.status, done.calendar_updated_at, done.decision_reason)


def restore_until(case, patch):
    end = case.bounds[1]
    deadline_gap = timedelta(minutes=5)

    def cancelled(at):
        return NS(status="cancelled", status_before_cancel="confirmed", cancelled_at=at, restore_has_charge=False)
    for now, cancelled_at, want in ((end - EDGE, end - deadline_gap, end), (end, end - deadline_gap, None),
                                    (end + EDGE, end - deadline_gap, None),
                                    (end - 2 * EDGE, end - EDGE, None),     # not yet cancelled: window not open
                                    (end - EDGE, end - EDGE, end - EDGE + deadline_gap)):  # opens inclusively
        freeze(patch, now)
        yield (NS(), cancelled(cancelled_at)), {}, want, None
    yield (NS(), NS(status="confirmed", status_before_cancel="", cancelled_at=None, restore_has_charge=False)), {}, None, None


TABLE = (
    ("bookings.services_schedule", "confirmed_overlap", overlap),
    ("bookings.services_schedule", "confirmed_occupancy", occupancy),
    ("bookings.services_schedule", "validate_buffer_change", buffer_change),
    ("bookings.member_notices", "booking_notices", notices),
    ("bookings.included_hours_ledger", "terms_for", terms),
    ("bookings.services_departure", "record_departure", departure),
    ("bookings.services_bookings", "reject_booking", rejection),
)
CASES = register(TABLE)
DATABASE_CASES = set(CASES)
CASES |= register((("bookings.serializers_reservation", "BookingAdminSerializer.get_restore_until", restore_until),))
