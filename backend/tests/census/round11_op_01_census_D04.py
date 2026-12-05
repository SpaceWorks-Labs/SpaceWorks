"""Round 11 lane ``op`` shard 01 (decision 760): operations report calendar helpers that need no database.

Three shapes, each one data-driven builder fed by a table (operation key -> how to call it):

* **bucket** - ``f(instant, grain, space) -> label``: the New York calendar day an instant falls on, folded to
  its ISO week (Monday) or month (the 1st). Probed one microsecond either side of the scenario day's local
  midnights, so the UTC date (a different day in all five scenarios) can never pass.
* **day bounds** - helpers that return the UTC instants of a tenant's local midnights (23/24/25-hour days).
* **slices** - generators that walk a window in real UTC hours or local-day segments; the totals and the
  repeated/skipped local hour are asserted against independent arithmetic.
"""
from datetime import timedelta
from decimal import Decimal

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_op_world_census_D04 import (
    HOUR, NY, ONE_DAY, freeze_clock, label, local_midnight, next_boundary, probe_instants)
from tests.census.scenarios_census_D04 import EDGE, key

GRAINS = ("day", "week", "month")

# key -> call(invoke, space, at, grain) -> the label as an ISO date string
BUCKETS = {
    key("operations.reports_ab_common", "bucket"): lambda invoke, space, at, grain: invoke(at, space, grain).isoformat(),
    key("operations.reports_machine_common", "bucket"): lambda invoke, space, at, grain: invoke(at, grain, space),
    key("operations.reports_de_common", "period_at"):
        lambda invoke, space, at, grain: invoke(at, grain, space).date().isoformat(),
    key("operations.reports_finance", "_period"): lambda invoke, space, at, grain: invoke(space, at, grain),
}


def bucket_builder(call):
    def exercise(invoke, case, patch):
        space = case.space()
        for grain in GRAINS:
            for at, day in probe_instants(case):
                assert call(invoke, space, at, grain) == label(day, grain).isoformat(), (grain, at)
        with pytest.raises(ValueError):
            call(invoke, space, case.bounds[1], "year")
    return exercise


def at_noon(case, invoke, patch):
    """``_at_noon``: despite its name it opens the local day - the instant of that day's local midnight."""
    start, end = case.bounds
    space = case.space()
    assert invoke(space, case.date) == start
    assert invoke(space, case.date + ONE_DAY) == end
    assert invoke(space, case.date - ONE_DAY) == local_midnight(case.date - ONE_DAY)


def previous_month(case, invoke, patch):
    """``_previous_month``: [first of last local month, first of this local month) as local midnights."""
    space = case.space()
    end = case.bounds[1]
    for now, day in ((end - EDGE, case.date), (end, case.date + ONE_DAY), (case.bounds[0], case.date)):
        first_this = day.replace(day=1)
        first_last = (first_this - ONE_DAY).replace(day=1)
        assert invoke(space, now) == (local_midnight(first_last), local_midnight(first_this)), now


def today_bounds(case, invoke, patch):
    """``_today_bounds``: the tenant's local day around ``local_now``, [midnight, next midnight)."""
    space = case.space()
    start, end = case.bounds
    for at, low, high in ((end - EDGE, start, end), (start, start, end),
                          (end, end, local_midnight(case.date + 2 * ONE_DAY))):
        freeze_clock(patch, at)
        assert invoke(space) == (low, high), at


def calendar_periods(case, invoke, patch):
    """``calendar_periods``: contiguous period rows clipped to [first, last), labelled by the local period start."""
    space = case.space()
    start, end = case.bounds
    after = local_midnight(case.date + 2 * ONE_DAY)
    assert list(invoke(space, start, end, "day")) == [(case.date.isoformat(), start, end)]
    assert list(invoke(space, start, after, "day")) == [(case.date.isoformat(), start, end),
                                                       ((case.date + ONE_DAY).isoformat(), end, after)]
    assert list(invoke(space, end, start, "day")) == []  # an empty or inverted window yields nothing
    for grain in ("week", "month"):
        edge_after = local_midnight(next_boundary(case.date, grain))
        rows = list(invoke(space, start, edge_after + HOUR, grain))
        assert rows == [(label(case.date, grain).isoformat(), start, edge_after),
                        (next_boundary(case.date, grain).isoformat(), edge_after, edge_after + HOUR)], grain
    with pytest.raises(ValueError):
        list(invoke(space, start, end, "year"))


def window_hours(case):
    start, end = case.bounds
    total = int((end - start) / HOUR)
    return start, end, total, [(start + HOUR * index).astimezone(NY) for index in range(total)]


def hour_cells(case, invoke, patch):
    """``hour_cells``: one cell per REAL hour, so a 23-hour day has 23 cells and a 25-hour day repeats 01:00."""
    space = case.space()
    start, end, total, locals_ = window_hours(case)
    cells = list(invoke(start, end, space))
    assert [(cell[0][1], cell[0][2]) for cell in cells] == [(local.weekday(), local.hour) for local in locals_]
    assert {cell[0][0] for cell in cells} == {case.date.isoformat()}
    assert all(weight == Decimal(1) for _, weight in cells) and len(cells) == total
    clipped = list(invoke(start, end, space, (start + HOUR, end - HOUR)))  # a date_range clips both ends
    assert len(clipped) == total - 2


def hour_slices(case, invoke, patch):
    """``_hour_slices``: the same real-hour walk; a half-past start yields a leading half-hour slice."""
    space = case.space()
    start, end, total, locals_ = window_hours(case)
    slices = list(invoke(start, end, space))
    assert [local.hour for local, _ in slices] == [local.hour for local in locals_]
    assert all(float(weight) == 1.0 for _, weight in slices)
    shifted = list(invoke(start + timedelta(minutes=30), end, space))
    assert float(shifted[0][1]) == 0.5 and len(shifted) == total


def segments(case, invoke, patch, *, scale):
    """Local-day/week/month segments of a window: a window starting at a local midnight and ending one hour past
    the next period boundary yields exactly the closing period, then the one-hour spill into the next."""
    space = case.space()
    start = case.bounds[0]
    for grain in GRAINS:
        stop = local_midnight(next_boundary(case.date, grain))
        full = invoke(start, stop, grain, space)
        spill = invoke(start, stop + HOUR, grain, space)
        assert list(full) == [(label(case.date, grain).isoformat(), scale((stop - start).total_seconds()))], grain
        assert list(spill) == [(label(case.date, grain).isoformat(), scale((stop - start).total_seconds())),
                               (next_boundary(case.date, grain).isoformat(), scale(3600))], grain


SEGMENTS = {  # key -> scale(seconds) -> the unit the helper yields
    key("operations.reports_j_devices", "_segments"): float,
    key("operations.reports_machine_downtime", "_period_segments"): lambda seconds: Decimal(str(seconds)) / Decimal(3600),
}

TRIGGERS = {
    key("operations.schedule", "_at_noon"): at_noon,
    key("operations.reports_membership_summary", "_previous_month"): previous_month,
    key("operations.dashboard_programmes", "_today_bounds"): today_bounds,
    key("operations.reports_fg_common", "calendar_periods"): calendar_periods,
    key("operations.reports_machine_heatmap", "hour_cells"): hour_cells,
    key("operations.reports_booking_analytics", "_hour_slices"): hour_slices,
}


def adapter(operation, exercise):
    return callable_case(operation, lambda invoke, scenario, patch: exercise(scenario, invoke, patch))


CASES = {operation: adapter(operation, lambda case, invoke, patch, w=witness: w(case, invoke, patch))
         for operation, witness in TRIGGERS.items()}
CASES.update({operation: callable_case(operation, bucket_builder(call)) for operation, call in BUCKETS.items()})
CASES.update({operation: adapter(operation, lambda case, invoke, patch, s=scale: segments(case, invoke, patch, scale=s))
              for operation, scale in SEGMENTS.items()})
DATABASE_CASES = set()  # a Space-like namespace and the frozen clock are enough: nothing here reads a table
