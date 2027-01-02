"""Round 11 lane ``r5`` shard 04 (decision 760): booking / event / presence window families on persisted rows.

Two shapes, both built from ``round11_op_world_census_D04`` rows in a New York tenant (plus a foreign tenant that must
never appear):

* **half-open window overlap** ``starts_at < high AND ends_at > low`` - a row that only TOUCHES a window edge is
  outside, one microsecond inside is in (``_reservations``, ``schedule._bookings``);
* **liveness at the clock** - the row's end against ``now`` (``limits_usage._bookings`` strict, ``_events`` inclusive
  ``>=``) and the broadcast window ``window_start <= starts_at < window_end AND starts_at > now``.
"""
from importlib import import_module
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_world import seed_world
from tests.census.round10_expiry_census_D04 import edges
from tests.census.round11_mk_world_census_D04 import freeze_module
from tests.census.round11_op_world_census_D04 import HOUR, booking, event, freeze_clock
from tests.census.scenarios_census_D04 import EDGE, key


def confirmed(world, starts, ends, name):
    from apps.bookings.models import Booking

    row = booking(world, starts, ends, name)
    Booking.objects.filter(pk=row.pk).update(status=Booking.Status.CONFIRMED)
    return row


def overlap(ask):
    """Rows around a [start, end) window: touching an edge is outside, one microsecond inside is in."""
    def witness(case, invoke, patch):
        world, stranger = seed_world(case.now), seed_world(case.now)
        start, end = case.bounds
        for name, low, high, inside in (("touch_low", start - HOUR, start, False), ("inside_low", start - HOUR, start + EDGE, True),
                                        ("touch_high", end, end + HOUR, False), ("inside_high", end - EDGE, end + HOUR, True),
                                        ("equal", start, end, True), ("before", start - 2 * HOUR, start - HOUR, False)):
            row, foreign = confirmed(world, low, high, name), confirmed(stranger, low, high, "Foreign " + name)
            found = ask(invoke, world, row, start, end)
            assert (row.pk in found) is inside, (name, "own row")
            assert foreign.pk not in found, (name, "foreign tenant")
    return witness


def schedule_ids(invoke, world, row, low, high):
    return {entry["id"] for entry in invoke(world.actor, world.space, low, high)}


def reservation_ids(invoke, world, row, low, high):
    return {item.pk for item in invoke(world.space.pk, "bookable_space", row.space_id, (low, high), None, None)}  # no row cap, no reader to narrow to


def occupancy_ids(invoke, world, row, low, high):
    return {item.pk for item in invoke(row.space, low, high)}


def booking_count(case, invoke, patch):
    """``_bookings``: an unfinished booking counts toward the plan limit strictly BEFORE its end instant."""
    world = seed_world(case.now)
    end = case.bounds[1]
    confirmed(world, case.bounds[0], end, "Counted")
    for at, counted in zip(edges(case), (1, 0, 0), strict=True):
        patch.setattr(import_module("django.utils.timezone"), "now", lambda at=at: at)
        assert invoke(world.space) == counted, at


def event_count(case, invoke, patch):
    """``_events``: a published event counts until its end is PASSED (``ends_at >= now``, inclusive)."""
    world = seed_world(case.now)
    event(world, case.bounds[0], case.bounds[1])
    for at, counted in zip(edges(case), (1, 1, 0), strict=True):
        freeze_module(patch, import_module("apps.makerspaces.limits_usage"), at)
        assert invoke(world.space) == counted, at


def broadcast_bookings(case, invoke, patch):
    """``bookings``: a campaign reaches bookings starting in [window_start, window_end) that have NOT started yet."""
    world = seed_world(case.now)
    start, end = case.bounds
    rows = {name: confirmed(world, at, at + HOUR, name) for name, at in (
        ("before_window", start - EDGE), ("at_start", start), ("inside", end - HOUR), ("at_end", end))}
    campaign = NS(space_id=rows["inside"].space_id, makerspace_id=world.space.pk, statuses=("pending", "confirmed"),
                  window_start=start, window_end=end, created_by_id=None)  # no sender: the unit narrowing is not under proof
    for name in ("before_window", "at_start", "at_end"):  # one campaign per space: probe the other rooms separately
        other = NS(**{**vars(campaign), "space_id": rows[name].space_id})
        freeze_clock(patch, start - HOUR - HOUR)
        found = {item.pk for item in invoke(other)}
        assert (rows[name].pk in found) is (name == "at_start"), name
    freeze_clock(patch, end - HOUR - EDGE)
    assert {item.pk for item in invoke(campaign)} == {rows["inside"].pk}
    freeze_clock(patch, end - HOUR)  # the booking now starts AT the clock: already started, not reached
    assert {item.pk for item in invoke(campaign)} == set()


_OPERATIONS = (
    ("operations.reports_booking_exports", "_reservations", overlap(reservation_ids)),
    ("operations.schedule", "_bookings", overlap(schedule_ids)),
    ("makerspaces.limits_usage", "_bookings", booking_count),
    ("makerspaces.limits_usage", "_events", event_count),
    ("bookings.broadcasts", "bookings", broadcast_bookings),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _OPERATIONS}
DATABASE_CASES = set(CASES)
