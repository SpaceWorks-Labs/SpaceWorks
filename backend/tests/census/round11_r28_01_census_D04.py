"""Round 28 shard 01 (decisions 627, 760): event calendar artifacts, the event clock and the venue-conflict window. New York space, real functions.

* ``services_calendar.render_public_series_calendar`` / ``_series_copy_component``  the series master / retired copy DTSTART is the LOCAL anchor (date + wall time in the SERIES zone), DST-correct, never the UTC day
* ``badge_live_fields.event_clock``    the event's own zone prints the evening of a 23:30 local event on that local day; an empty or unknown name falls back to the SPACE zone
* ``venue_conflicts.conflicts``        the window is ``[max(start, now), end)``: a window that ended at / before the clock is empty, and the busy lookup starts at ``now`` once the window began
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
_E = "events."


def _series(scenario, patch):
    from apps.events import services_series
    from apps.makerspaces.models import DEFAULT_ENABLED_MODULES, Makerspace
    from tests.account_split.sweep_g2_helpers import staff_user
    slug = "r28-cal-" + uuid4().hex[:8]
    space = Makerspace.objects.create(name=slug, slug=slug, enabled_modules=sorted({*DEFAULT_ENABLED_MODULES, "events"}), timezone="America/New_York")
    actor = staff_user(space, "m" + uuid4().hex[:10])
    start = datetime.combine(scenario.date, time(10), tzinfo=NY).astimezone(dt_timezone.utc)
    freeze(patch, start - 3 * timedelta(days=1))
    series, _ = services_series.create_series(makerspace=space, actor=actor, title="R28 " + uuid4().hex[:6], recurrence_timezone="America/New_York",
                                              dtstart_local_date=scenario.date, dtstart_local_time=time(10), recurrence_rule="FREQ=DAILY;COUNT=2",
                                              duration_minutes=60)
    return series, start


def _components(blob, name="VEVENT"):
    from icalendar import Calendar
    return [c for c in Calendar.from_ical(blob).walk() if c.name == name]


def series_calendar(scenario, patch):
    from apps.events.services_calendar import render_public_series_calendar
    series, start = _series(scenario, patch)
    master = _components(render_public_series_calendar(series))[0]
    assert master.decoded("dtstart") == start, scenario.name  # 10:00 on the series' LOCAL day (EST or EDT), not UTC midnight + 10h
    assert master.decoded("dtend") == start + timedelta(minutes=60), scenario.name
    assert master["status"] == "CONFIRMED" and series.recurrence_timezone == "America/New_York"


def copy_component(scenario, patch):
    from apps.events.services_calendar import _series_copy_component
    series, start = _series(scenario, patch)
    unlisted = NS(is_public=False, listing="unlisted", page_state="offline", calendar_uid="copy-uid", calendar_sequence=2, calendar_updated_at=series.calendar_updated_at)
    got = _series_copy_component(series, unlisted)
    assert got.decoded("dtstart") == start and got.decoded("dtend") == start + timedelta(minutes=60), scenario.name
    assert str(got["status"]) == "CANCELLED" and "copy-uid" in str(got["uid"])  # retired through the series' own local times only


def event_clock(invoke, case, patch):
    late = case.bounds[1] - timedelta(minutes=30)  # 23:30 local on the scenario day
    own = NS(timezone_name="America/New_York", makerspace=NS(timezone="Asia/Kolkata"))
    assert late.astimezone(invoke(own)).date() == case.date
    assert late.astimezone(invoke(own)).date() != (late + timedelta(minutes=30)).astimezone(invoke(own)).date()  # the next local midnight is the next day
    for blank in ("", "Not/AZone"):
        got = invoke(NS(timezone_name=blank, makerspace=NS(timezone="America/New_York")))
        assert str(got) == "America/New_York", blank
    assert str(invoke(NS(timezone_name="Asia/Kolkata", makerspace=NS(timezone="America/New_York")))) == "Asia/Kolkata"


def conflicts(invoke, case, patch):
    from apps.bookings import busy_overlay
    seen = []
    patch.setattr(busy_overlay, "busy_blocks", lambda space, lo, hi, **kw: seen.append((lo, hi)) or [])
    patch.setattr("apps.events.venue_conflicts.may_see_detail", lambda actor, space: False)
    end = case.bounds[1]
    booking = NS(status="confirmed", space=NS())
    for at, asked in zip((end - EDGE, end, end + EDGE), (1, 0, 0), strict=True):
        freeze(patch, at)
        del seen[:]
        assert invoke(None, booking, end - timedelta(days=1), end) == []
        assert len(seen) == asked, (case.name, at)
        if asked:
            assert seen == [(at, end)], (case.name, at)  # the lookup starts at NOW once the window has begun
    freeze(patch, end - timedelta(days=2))
    del seen[:]
    invoke(None, booking, end - timedelta(days=1), end)
    assert seen == [(end - timedelta(days=1), end)], case.name  # a future window keeps its own start
    del seen[:]
    assert invoke(None, NS(status="cancelled", space=NS()), end - timedelta(days=1), end) == [] and not seen


CASES = {
    key(_E + "services_calendar", "render_public_series_calendar"): series_calendar,
    key(_E + "services_calendar", "_series_copy_component"): copy_component,
    key(_E + "badge_live_fields", "event_clock"): callable_case(key(_E + "badge_live_fields", "event_clock"), event_clock),
    key(_E + "venue_conflicts", "conflicts"): callable_case(key(_E + "venue_conflicts", "conflicts"), conflicts),
}
DATABASE_CASES = {key(_E + "services_calendar", "render_public_series_calendar"), key(_E + "services_calendar", "_series_copy_component")}
