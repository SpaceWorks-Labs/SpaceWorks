"""Round 22B shard 05 (decisions 627, 898): booking windows and recurrences in a persisted non-UTC space.

* ``services_recurrence.create_recurring_bookings``  a weekly series keeps its LOCAL wall time (the offset changes across a DST change, so
                                                     occurrences are NOT 7 x 24 h apart there); a wall time the clock change deletes is a
                                                     ``conflict`` row, never a silently shifted booking
* ``services_broadcasts.compose``                    the window may start up to one minute in the past (inclusive), must end after now, and
                                                     within 366 ELAPSED days (inclusive) - exact ``timedelta`` maths on instants
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r22b_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
WEEK = timedelta(days=7)


def _room(world):
    from apps.bookings.models import BookableSpace
    return BookableSpace.objects.create(makerspace=world.space, name="Census room", created_by=world.actor)


def recurring(invoke, case, patch):
    from apps.bookings import services_recurrence as module
    world = mk_world(case)
    patch.setattr(module, "feature_enabled", lambda space, feature: True)
    # The scenario day is the SECOND occurrence: the series starts one week before at the same local wall time.
    for hour, minute in ((10, 0), (2, 30)):
        first = datetime.combine(case.date - WEEK, time(hour, minute), tzinfo=NY)
        room = _room(world)  # a fresh resource per series, so the two series never share a calendar
        freeze(patch, first - timedelta(days=1))
        rows = invoke(room, actor=world.actor, starts_at=first, ends_at=first + timedelta(hours=1), count=2,
                      name="Census", email="census@example.test", phone="1", member=world.member)
        wall = datetime.combine(case.date, first.time().replace(tzinfo=None))
        exists = wall.replace(tzinfo=NY).astimezone(UTC).astimezone(NY).replace(tzinfo=None) == wall  # zoneinfo keeps a gap wall time until it round-trips
        assert rows[0]["booking_id"] is not None and rows[0]["starts_at"].astimezone(NY).replace(tzinfo=None) == first.replace(tzinfo=None), rows
        if exists:
            assert rows[1]["starts_at"].astimezone(NY).replace(tzinfo=None) == wall, (case.name, rows[1])
            assert rows[1]["starts_at"] - rows[0]["starts_at"] == WEEK + (first.utcoffset() - rows[1]["starts_at"].astimezone(NY).utcoffset()), case.name
            assert rows[1]["ends_at"] - rows[1]["starts_at"] == timedelta(hours=1)
        else:
            assert rows[1]["status"] == "conflict" and rows[1]["booking_id"] is None, (case.name, rows[1])


def compose(invoke, case, patch):
    world = mk_world(case)
    room = _room(world)
    now = case.now
    freeze(patch, now)

    def attempt(start, end):
        try:
            return invoke(room, world.actor, subject="Census", body="Census", window_start=start, window_end=end).pk
        except ValidationError:
            return None
    minute, year = timedelta(minutes=1), timedelta(days=366)
    assert attempt(now - minute - EDGE, now + timedelta(hours=1)) is None, "a window starting before now-1min is refused"
    assert attempt(now - minute, now + timedelta(hours=1)) is not None, "now-1min is inclusive"
    assert attempt(now, now) is None and attempt(now - minute, now) is None, "the end must be strictly after now"
    assert attempt(now, now + EDGE) is not None, "one microsecond after now is enough"
    assert attempt(now, now + year) is not None, "366 elapsed days is inclusive"
    assert attempt(now, now + year + EDGE) is None, "one microsecond more is refused"


def _case(name, exercise):
    operation = key("bookings." + name[0], name[1])
    return operation, callable_case(operation, exercise)


CASES = dict([
    _case(("services_recurrence", "create_recurring_bookings"), recurring),
    _case(("services_broadcasts", "compose"), compose),
])
DATABASE_CASES = set(CASES)
