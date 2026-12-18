"""Round 22B shared helpers (decisions 627, 760): ONE differential window prover for report / listing builders.

A reporting function answers "what happened in ``[start, end)``" for a tenant. ``window_case`` proves its boundary without
trusting the product's own arithmetic: for every maker it builds ONE persisted row at each of the four instants around the
scenario's New York local day (``start-1us``, ``start``, ``end-1us``, ``end``), calls the REAL function before and after every
insertion, and asserts the output CHANGED exactly as ``expected`` says. The maker's own row is the oracle (never a count the
product computed), a wide-open sanity row is implied by every True entry, and a row of the stranger tenant at ``start`` must
leave the own tenant's output untouched.

* ``HALF_OPEN``      a row stamped at the instant counts when ``start <= t < end``
* ``ENDS_AFTER``     a row that ENDS at the instant counts when ``t > start`` and ``t - 1h < end``
* ``STARTS_BEFORE``  a row that STARTS at the instant counts when ``t < end`` and ``t + 1h > start``
* ``calendar=True``  the window is a ``CalendarDateRange`` carrying the local dates (what a report request builds)
"""
import json
from dataclasses import asdict, is_dataclass
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp  # noqa: F401 (re-exported to shards)
from tests.census.round11_op_world_census_D04 import NY
from tests.census.round11_r5_world_census_D04 import freeze, tenants  # noqa: F401 (freeze re-exported to shards)
from tests.census.scenarios_census_D04 import EDGE

HOUR = timedelta(hours=1)
HALF_OPEN = (False, True, True, False)
ENDS_AFTER = (False, False, True, True)
STARTS_BEFORE = (True, True, True, False)


def snap(value):
    """A stable text of whatever a builder returns (ReportResult, dict, list, queryset rows)."""
    return json.dumps(value, sort_keys=True, default=lambda o: asdict(o) if is_dataclass(o) else str(o))


def local_day(at):
    """The New York calendar date of an instant, derived with zoneinfo (independent of the product's helpers)."""
    return at.astimezone(NY).date()


def window_of(case, calendar):
    start, end = case.bounds
    if not calendar:
        return (start, end)
    from apps.operations.report_date_ranges import CalendarDateRange
    return CalendarDateRange((start, end), labels=(case.date, case.date + timedelta(days=1)))


def window_case(operation, call, makers, *, calendar=False, foreign=True, setup=None):
    """Adapter for ``operation``. ``call(invoke, tenant, window)`` runs it; ``makers`` is ``((maker, expected), ...)`` with
    ``maker(tenant, at, i)`` creating one row at instant ``at`` (``i`` = probe number, for rows needing their own parent);
    ``setup(tenant)`` builds the parents once per tenant BEFORE the first baseline."""
    def exercise(invoke, case, patch):
        start, end = case.bounds
        window = window_of(case, calendar)
        for maker, expected in makers:
            own, other = tenants(mk_world(case))
            for tenant in (own, other):
                if setup:
                    setup(tenant)
            for i, (at, want) in enumerate(zip((start - EDGE, start, end - EDGE, end), expected, strict=True)):
                before = snap(call(invoke, own, window))
                maker(own, at, i)
                after = snap(call(invoke, own, window))
                assert (before != after) is want, (operation, case.name, at, "expected change" if want else "expected none")
            if foreign:
                before = snap(call(invoke, own, window))
                maker(other, start, 0)
                assert snap(call(invoke, own, window)) == before, (operation, case.name, "foreign tenant leaked")
    return callable_case(operation, exercise)


CASES = {}  # the loader skips an empty group; this module registers nothing itself
DATABASE_CASES = set()
