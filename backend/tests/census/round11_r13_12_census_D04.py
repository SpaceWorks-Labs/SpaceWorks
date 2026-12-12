"""Round 13 shard 12 (decisions 627, 680): ``local_time.add_local_days`` - N CALENDAR days in the space zone, the local wall time kept.

Decision 627 / owner rule 680: a loan renewal (and a fresh loan's due date) adds whole calendar days in the space's zone, so a due time of 18:00 local stays 18:00 local across a DST change
(an elapsed-24h step would drift to 17:00 or 19:00). Every expectation is built independently with ``zoneinfo`` from the New York scenario day:

* from 18:00 local the evening before the scenario day, +1 / +2 / +3 days is 18:00 local on that calendar day (the spring scenario crosses 23 h, the fall scenario 25 h)
* spring: 02:30 the day before the gap, +1 day names the nonexistent 02:30 of the scenario day and shifts forward by the gap to 03:30 EDT (07:30Z)
* fall: 01:30 the day before the repeated hour, +1 day names the ambiguous 01:30 and takes the FIRST fold (05:30Z, EDT)
* a date past ``date.max`` raises ``OverflowError`` (the renewal refuses it as ``due_date_out_of_range``)
"""
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)


def _at(day, wall):
    return datetime.combine(day, wall).replace(tzinfo=NY).astimezone(UTC)


def add_days(invoke, case, patch):
    space, before = case.space(), case.date - DAY
    start = _at(before, time(18, 0))
    for days in (1, 2, 3):
        assert invoke(space, start, days) == _at(before + days * DAY, time(18, 0)), (case.name, days)
    assert invoke(space, start, 0) == start
    if case.name == "spring":
        assert invoke(space, _at(before, time(2, 30)), 1) == datetime(2024, 3, 10, 7, 30, tzinfo=UTC)
    if case.name == "fall":
        assert invoke(space, _at(before, time(1, 30)), 1) == datetime(2024, 11, 3, 5, 30, tzinfo=UTC)
    try:
        invoke(space, datetime(9999, 12, 31, 12, 0, tzinfo=UTC), 1)
    except OverflowError:
        pass
    else:
        raise AssertionError("a date past date.max must raise OverflowError")


CASES = {key("makerspaces.local_time", "add_local_days"): callable_case(key("makerspaces.local_time", "add_local_days"), add_days)}
