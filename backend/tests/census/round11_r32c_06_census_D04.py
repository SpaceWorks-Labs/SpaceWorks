"""Round 32 lane C, shard 06 (decisions 627, 760, 1016): the staff availability board covers whole LOCAL days.

``staff_availability.availability``  the board for a window shows the space's whole local day(s) it touches: the range starts at the local midnight of the window's first day and ends at
the local midnight AFTER the window's last day (so a window ending exactly at a local midnight pulls the whole next day in), and a booking is listed only when it overlaps the range with
STRICT inequalities (a booking ending exactly at the range start, or starting exactly at its end, is not listed). The window is the New York scenario day (``[start, end)``); the oracle is an
independent ``zoneinfo`` computation of the local midnights, not the product's helper.
"""
from datetime import datetime, time, timedelta, UTC
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_ad2_world_census_D04 import bookable, booking, seed_world
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY = timedelta(hours=1), timedelta(days=1)
NY = ZoneInfo("America/New_York")


def local_midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY).astimezone(UTC)


def board(invoke, case, patch):
    world = seed_world(case.now)
    start, end = case.bounds
    room = bookable(world, approval_mode="instant")
    touching_before = booking(room, start - HOUR, start)  # ends exactly at the range start: not listed
    inside = booking(room, start, start + HOUR)
    last_of_range = local_midnight(case.date + 2 * DAY)
    touching_after = booking(room, last_of_range, last_of_range + HOUR)  # starts exactly at the range end: not listed
    result = invoke(world.actor, room, starts_at=start, ends_at=end - HOUR)
    first, last = local_midnight(case.date), local_midnight(case.date + DAY)
    assert (result["range_starts_at"], result["range_ends_at"]) == (first, last), (case.name, result["range_starts_at"], result["range_ends_at"])
    assert [row["booking_id"] for row in result["busy"]] == [inside.pk], (case.name, [row["booking_id"] for row in result["busy"]])
    # the end is exclusive: a window ending exactly at the next local midnight stays on this day ...
    whole = invoke(world.actor, room, starts_at=start, ends_at=end)
    assert (whole["range_starts_at"], whole["range_ends_at"]) == (first, last), (case.name, whole["range_ends_at"])
    # ... and one microsecond past it pulls that whole next day in
    wide = invoke(world.actor, room, starts_at=start, ends_at=end + EDGE)
    assert (wide["range_starts_at"], wide["range_ends_at"]) == (first, last_of_range), (case.name, wide["range_ends_at"])
    assert [row["booking_id"] for row in wide["busy"]] == [inside.pk], case.name
    assert touching_before.pk and touching_after.pk


_A = key("bookings.staff_availability", "availability")
CASES = {_A: callable_case(_A, board)}
DATABASE_CASES = set(CASES)
