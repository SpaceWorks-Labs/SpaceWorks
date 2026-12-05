"""Round 11 round-10 (``r10``) shared builders (decisions 760, 832): ONE world serves many rows.

``bucketed(maker, extract, ...)`` is the adapter for a REPORT BUILDER that groups rows by the tenant's local calendar day
(``period_expression``) and clips them with a ``[start, end)`` date range. It stores one row at each of the four instants
around the scenario day's local midnights (``start - 1us``, ``start``, ``end - 1us``, ``end``: the New York day, never
the UTC date, in all five scenarios), calls the REAL builder and asserts the independent oracle:

* no range: the rows fall in day ``-1`` / ``0`` / ``0`` / ``+1`` (a UTC-date rule would put them elsewhere);
* range ``(start, end)``: only the two rows of day ``0`` remain (inclusive start, exclusive end);
* week and month grains fold the same four days to their Monday / first-of-month labels.
"""
from collections import Counter
from datetime import timedelta

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE

DAY = timedelta(days=1)


def week_label(day):
    return day - timedelta(days=day.weekday())


def month_label(day):
    return day.replace(day=1)


def new_row(model_path, field, **extra):
    """Maker ``(tenant, instant) -> row`` with ``field`` stored at ``instant`` (``auto_now_add`` safe)."""
    from tests.census.round11_r5_world_census_D04 import make
    return make(model_path, field, **extra)


def _by_space_pk(invoke, own, date_range, grain):
    return invoke(own.space.pk, date_range=date_range, grain=grain)


def bucketed(maker, extract, *, grains=("week", "month"), call=_by_space_pk):
    """``extract(result) -> iterable of (period, weight)``; ``call(invoke, tenant, date_range, grain)`` defaults to ``invoke(space_pk, date_range=, grain=)``."""
    def exercise(invoke, case, patch):
        own = tenants(mk_world(case))[0]
        start, end = case.bounds
        for instant in (start - EDGE, start, end - EDGE, end):
            freeze(patch, instant)  # an ``auto_now_add`` column of an append-only table is stamped by the clock, never UPDATEd
            maker(own, instant)
        days = [case.date - DAY, case.date, case.date, case.date + DAY]

        def totals(date_range, grain):
            found = Counter()
            for period, weight in extract(call(invoke, own, date_range, grain)):
                found[str(period)[:10]] += weight
            return found

        assert totals(None, "day") == Counter(str(day) for day in days), (case.name, totals(None, "day"))
        assert totals((start, end), "day") == Counter({str(case.date): 2}), (case.name, totals((start, end), "day"))
        for grain in grains:
            label = {"week": week_label, "month": month_label}[grain]
            assert totals(None, grain) == Counter(str(label(day)) for day in days), (case.name, grain)
    return exercise


def bucketed_case(operation, maker, extract, **options):
    return callable_case(operation, bucketed(maker, extract, **options))
