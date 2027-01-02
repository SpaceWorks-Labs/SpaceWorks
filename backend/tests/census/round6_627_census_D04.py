"""Decision 627 as executable D04 cases (no product edits; violating sites are strict-pinned).

Two decided rules:

1. A per-day quota/rate counter counts the SPACE's local day (its configured timezone), never
   the UTC day.  A counter row written or read in the 30 minutes before the space's local
   midnight must carry that local date (the scenarios put the clock there on purpose).
2. A notice or document renders every date/time in the space's timezone, never the platform
   default zone (``TIME_ZONE`` is UTC in this deployment).

The product now derives both from ``to_local(space, ...)`` (product wave L); the three operations
below are ordinary passing witnesses and carry no xfail.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.adapters.d04_world import seed_world
from tests.census.scenarios_census_D04 import EDGE, SCENARIOS, key

# The EVENT's label of the scenario clock: case.now is 23:30 in the space (New York), 22:30 at a Chicago event.
LOCAL_PAY_BY = {"spring": "10 Mar 2024 22:30 CDT", "fall": "03 Nov 2024 22:30 CST", "month_end": "31 Jan 2024 22:30 CST",
                "leap_end": "29 Feb 2024 22:30 CST", "year_end": "31 Dec 2024 22:30 CST"}


def telemetry_day(case, patch):
    from apps.devices import telemetry_drops
    from apps.devices.models import AdapterTelemetryDrop

    world, (start, end) = seed_world(case.now), case.bounds
    for at, count in ((start, 1), (end - EDGE, 2), (end, 4)):
        patch.setattr(telemetry_drops.timezone, "now", lambda at=at: at)
        yield Probe({"makerspace_id": world.space.pk, "count": count}, None)
    rows = dict(AdapterTelemetryDrop.objects.filter(makerspace=world.space).values_list("day", "count"))
    assert rows == {case.date: 3, case.date + timedelta(days=1): 4}


def telemetry_window(case, patch):
    from apps.devices import telemetry_drops
    from apps.devices.models import AdapterTelemetryDrop

    world = seed_world(case.now)
    AdapterTelemetryDrop.objects.create(makerspace=world.space, day=case.date, count=7)
    AdapterTelemetryDrop.objects.create(makerspace=world.space, day=case.date - timedelta(days=1), count=5)
    patch.setattr(telemetry_drops.timezone, "now", lambda: case.now)  # 23:30 local: today is still the scenario day
    for days, total in ((1, 7), (2, 12), (3, 12)):
        yield Probe({"makerspace_id": world.space.pk, "days": days}, total)


def pay_window_copy(case, patch):
    event = NS(title="Census event", makerspace=case.space(), timezone_name="America/Chicago")
    registration = NS(event=event, pay_by=case.now)
    until = LOCAL_PAY_BY[case.name]
    yield Probe({"registration": registration, "event_name": "pay_window_opened"},
                ("Pay to keep your place at Census event",
                 f"Your place at Census event is held until {until}. Pay before then or it goes to the next person."))


_WITNESSES = (
    ("devices.telemetry_drops", "record_drop", telemetry_day, "CENSUS-D04-3",
     "the daily drop counter row is keyed by the UTC day, not the space's local day"),
    ("devices.telemetry_drops", "dropped_since", telemetry_window, "CENSUS-D04-4",
     "the 'today included' window starts from the UTC day, not the space's local day"),
    ("events.notices_pay_window", "_copy", pay_window_copy, "CENSUS-D04-11",
     "the pay-by time renders in the platform zone, not the event space's timezone"),
)
CASES = {key(module, name): point_adapter(key(module, name), witnesses) for module, name, witnesses, *_ in _WITNESSES}
DATABASE_CASES = {key(module, name) for module, name, witnesses, *_ in _WITNESSES if "telemetry" in module}
DEFECTS = {}  # the three witnesses pass since product wave L repaired decision 627 rules 1 and 2

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/events/notices_pay_window.py::_copy",  # makerspaces.local_time.in_zone
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
