"""Round 9 (decision 627): the filament trend groups prints by the SPACE's calendar month.

The printer is resolved to None so every queryset is empty (no rows needed); the real ``TruncMonth`` is
wrapped to record the ``tzinfo`` it was given. A month bucket is only the local month when the zone is the
space's own, so each scenario also checks that the recorded zone puts ``end - EDGE`` (the last microsecond
of the local day, a different UTC month in month_end/leap_end/year_end) in the scenario's local month.
"""
from django.db.models.functions import TruncMonth

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import EDGE, key

EMPTY = {
    "hours_all_time": 0.0, "hours_this_month": 0.0, "busiest_printer": None, "per_printer": [],
    "grams_all_time": 0.0, "by_brand": [], "filament_trend": [],
    "jobs": {"completed": 0,
             "status_counts": {name: 0 for name in
                               ("printing", "pending", "accepted", "completed", "collected", "failed", "rejected", "cancelled")},
             "queue": {"pending": 0, "accepted": 0, "printing": 0}},
}


def filament_trend_zone(case, patch):
    from apps.machines import public_printer_stats as module

    seen = []
    patch.setattr(module, "resolve_global_printer_type", lambda: None)
    patch.setattr(module, "TruncMonth", lambda *args, **kwargs: seen.append(kwargs.get("tzinfo")) or TruncMonth(*args, **kwargs))
    yield Probe({"makerspace": case.space()}, EMPTY)
    assert len(seen) == 1 and seen[0] is not None, seen  # the bucket zone is explicit, never the UTC default
    end = case.bounds[1]
    assert (end - EDGE).astimezone(seen[0]).month == case.date.month, (case.name, seen)
    assert end.astimezone(seen[0]).date() > case.date


_KEY = key("machines.public_printer_stats", "build_public_printer_stats")
CASES = {_KEY: point_adapter(_KEY, filament_trend_zone)}
DATABASE_CASES = {_KEY}
