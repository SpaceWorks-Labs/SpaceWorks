"""Round 19 shard 10 (decisions 627, 760): events venue - a room booking that overlaps the event window, built in a NON-UTC space.

Both functions test the HALF-OPEN interval overlap ``booking.starts_at < window_end AND booking.ends_at > window_start``: a booking that ends exactly when the window
starts, or starts exactly when it ends, does not clash; one microsecond of overlap does.  The window is the scenario's local day (23 / 25 hours on a DST day).

* ``venue_fees.refuse_room_already_booked``  a live (pending / confirmed), charged (non-house) booking of the room refuses the venue fee; cancelled and house bookings never count
* ``venue_holds.pending_linked_ids``         a PENDING booking that overlaps and is the retained decision booking of a live (draft / published) event is a hold
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r19_world_census_D04 import EDGE, mk_world, tenants
from tests.census.scenarios_census_D04 import key

HOUR = timedelta(hours=1)


def _room(own):
    from apps.bookings.models import BookableSpace
    return fill(BookableSpace, own.ctx, makerspace=own.space, name="Census room")


def _booking(own, room, starts_at, ends_at, **values):
    from apps.bookings.models import Booking
    return fill(Booking, {**own.ctx, type(room): room}, space=room, starts_at=starts_at, ends_at=ends_at, **{"status": "confirmed", "name": "Census", "email": "census@example.test", **values})


def _probes(start, end):
    """(booking start, booking end, clashes) against the window [start, end)."""
    return ((start - HOUR, start, False), (start - HOUR, start + EDGE, True), (end, end + HOUR, False), (end - EDGE, end + HOUR, True),
            (start, end, True), (start - HOUR, end + HOUR, True))


def room_already_booked(invoke, case, patch):
    from apps.events.venue_fees import OrderRefused as Refused
    own = tenants(mk_world(case))[0]
    room = _room(own)
    start, end = case.bounds
    event = NS(starts_at=start, ends_at=end)
    assert invoke(event, None) is None, case.name  # no room, nothing to clash with
    from apps.bookings.models import Booking

    def clashes():
        try:
            invoke(event, room)
        except Refused:
            return True
        return False
    for first, last, want in _probes(start, end):
        Booking.objects.filter(space=room).delete()
        _booking(own, room, first, last)
        assert clashes() is want, (case.name, first, last)
    for values in ({"status": "cancelled"}, {"is_house": True}):  # a cancelled or uncharged house booking never clashes
        Booking.objects.filter(space=room).delete()
        _booking(own, room, start, end, **values)
        assert clashes() is False, (case.name, values)
    Booking.objects.filter(space=room).delete()
    _booking(own, room, start, end, status="pending")
    assert clashes() is True, case.name


def pending_holds(invoke, case, patch):
    """A decision booking is immutable (its row is never deleted), so every probe gets its own room, event and booking."""
    from apps.events.models import Event
    from apps.events.models_booking_decision import EventBookingDecision
    own = tenants(mk_world(case))[0]
    start, end = case.bounds

    def hold(first, last, status):
        room = _room(own)
        event = fill(Event, own.ctx, makerspace=own.space, status="published", starts_at=start, ends_at=end)
        row = _booking(own, room, first, last, status=status)
        fill(EventBookingDecision, own.ctx, makerspace=own.space, event=event, booking=row, operation_id=uuid4())
        return row, room
    for first, last, want in _probes(start, end):
        row, room = hold(first, last, "pending")
        assert (row.pk in invoke(room, start, end)) is want, (case.name, first, last)
    row, room = hold(start, end, "confirmed")
    assert invoke(room, start, end) == [], case.name  # only a PENDING booking holds


_F, _H = key("events.venue_fees", "refuse_room_already_booked"), key("events.venue_holds", "pending_linked_ids")
CASES = {_F: callable_case(_F, room_already_booked), _H: callable_case(_H, pending_holds)}
DATABASE_CASES = set(CASES)
