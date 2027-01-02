"""Round 11 lane ``el``: pure tenant-day functions proved on the five New York boundary scenarios.

* ``expiry_for`` (id_programmes): a fixed ``valid_until`` is a DAY on the space's wall clock (decision 627), so the
  card is valid through the last microsecond before the space's next local midnight - a different instant from the
  UTC midnight in all five scenarios. ``days`` mode is an absolute elapsed span (instant arithmetic), ``none`` never ends.
* ``period_window`` (inventory): month/year/fy windows are half-open ``[local midnight, next local midnight)`` read on
  the space's clock; the independent oracle builds each bound with ``ZoneInfo`` (midnight never falls in a New York gap).
"""
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


def midnight(day):
    return datetime(day.year, day.month, day.day, tzinfo=NY).astimezone(UTC)


def programme(case, **values):
    return SimpleNamespace(makerspace=case.space(), validity_mode="none", valid_until=None, validity_days=None, **values)


def card_expiry(case, invoke, patch):
    end = case.bounds[1]
    issued = case.now
    fixed = programme(case)
    fixed.validity_mode, fixed.valid_until = "fixed_date", case.date
    assert invoke(fixed, issued) == end - EDGE  # last instant of the LOCAL day
    assert invoke(fixed, issued) != datetime.combine(case.date, datetime.max.time(), tzinfo=UTC)
    spans = programme(case)
    spans.validity_mode, spans.validity_days = "days", 30
    assert invoke(spans, issued) == issued + timedelta(days=30)  # elapsed time, not a calendar day
    assert invoke(programme(case), issued) is None
    undated = programme(case)
    undated.validity_mode = "fixed_date"
    assert invoke(undated, issued) is None


def stats_window(case, invoke, patch):
    space, now = case.space(), case.now
    today = case.date
    first = today.replace(day=1)
    nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
    month = invoke(space, "month", now=now)
    assert (month.start, month.end) == (midnight(first), midnight(nxt)), case.name
    assert month.label == first.strftime("%B %Y") and month.now == now
    assert month.start <= now < month.end  # now is still inside the local day it was read on
    year = invoke(space, "year", now=now)
    assert (year.start, year.end) == (midnight(date(today.year, 1, 1)), midnight(date(today.year + 1, 1, 1)))
    fy_year = today.year if today.month >= 4 else today.year - 1
    fy = invoke(space, "fy", now=now)
    assert (fy.start, fy.end) == (midnight(date(fy_year, 4, 1)), midnight(date(fy_year + 1, 4, 1)))
    assert fy.label.startswith("FY ")
    assert invoke(space, "all", now=now).start is None
    # one microsecond past the local day's end is the NEXT local day, whatever the UTC date says
    after = invoke(space, "month", now=case.bounds[1])
    assert after.start <= case.bounds[1] < after.end


_WITNESSES = (
    ("id_programmes.numbering", "expiry_for", card_expiry),
    ("inventory.public_stats_period", "period_window", stats_window),
)


def adapter(operation, witness):
    def exercise(invoke, scenario, patch):
        witness(scenario, invoke, patch)
    return callable_case(operation, exercise)


CASES = {key(module, name): adapter(key(module, name), witness) for module, name, witness in _WITNESSES}
DATABASE_CASES = set()
