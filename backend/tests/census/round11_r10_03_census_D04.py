"""Round 11 round-10 shard 03 (decision 832): ONE opening-hours world (the scenario day open 00:00-24:00, both neighbours closed).

``scenarios.space(hours=True)`` publishes the New York scenario day as open from local midnight to the next local midnight
(23 / 24 / 25 real hours); this shard closes the day before and after, so every row is asserted against the exact local
open window ``[start, end)``, never a UTC day:

* ``enforce_opening_hours`` / ``published_open_intervals`` (``bookings.services_schedule``)  a booking window (plus its buffers)
  must sit inside the open window; the published interval list is the window clipped to the asked range
* ``open_status`` (``makerspaces.open_status``)  closed with ``next_opens_at`` before the window, open with ``closes_at`` inside it
* ``open_hours`` (``reports_machine_sessions``)  the open hours inside a range are the REAL elapsed hours of the open window
* ``_day_intervals.wall`` (closure in ``makerspaces.local_time``)  runs inside ``_day_intervals``, whose proof asserts the window
* ``profile_activity_public.activity_window`` / ``daily_activity``  the activity window ends at the account's LOCAL today; day
  buckets are local days over ``[lower, upper)``
"""
from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from rest_framework.exceptions import ValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.calendar_cases_census_D04 import CASES as CALENDAR
from tests.census.scenarios_census_D04 import EDGE, key

NY = ZoneInfo("America/New_York")
DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


def _open_day(case):
    space = case.space(hours=True)
    for neighbour in (case.date - DAY, case.date + DAY):
        space.opening_hours["exceptions"][neighbour.isoformat()] = []
    return space


def _midnight(day):
    return datetime.combine(day, time.min, tzinfo=NY)


def _fails(call):
    try:
        call()
    except ValidationError:
        return True
    return False


def enforce(invoke, case, patch):
    makerspace, (start, end) = _open_day(case), case.bounds

    def booking(before=0, after=0):
        return NS(makerspace=makerspace, buffer_before_minutes=before, buffer_after_minutes=after)

    assert not _fails(lambda: invoke(booking(), start, end))
    assert _fails(lambda: invoke(booking(), start - EDGE, end))
    assert _fails(lambda: invoke(booking(), start, end + EDGE))
    assert not _fails(lambda: invoke(booking(30, 30), start + timedelta(minutes=30), end - timedelta(minutes=30)))
    assert _fails(lambda: invoke(booking(30, 30), start + timedelta(minutes=29), end - timedelta(minutes=30)))


def published(invoke, case, patch):
    makerspace, (start, end) = _open_day(case), case.bounds
    assert invoke(makerspace, start - HOUR, end + HOUR) == [{"starts_at": start, "ends_at": end}]
    assert invoke(makerspace, start + HOUR, end - HOUR) == [{"starts_at": start + HOUR, "ends_at": end - HOUR}]
    assert invoke(makerspace, end, end + HOUR) == []  # the next local day is closed


def status(invoke, case, patch):
    makerspace, (start, end) = _open_day(case), case.bounds
    reopens = _midnight(case.date + 2 * DAY).astimezone(start.tzinfo).isoformat()
    assert invoke(makerspace, start - EDGE) == {"open_now": False, "closes_at": None, "next_opens_at": start.isoformat()}
    for at in (start, end - EDGE):
        assert invoke(makerspace, at) == {"open_now": True, "closes_at": end.isoformat(), "next_opens_at": None}, at
    closed = invoke(makerspace, end)
    assert closed["open_now"] is False and closed["closes_at"] is None, case.name
    assert datetime.fromisoformat(closed["next_opens_at"]) == _midnight(case.date + 2 * DAY), (case.name, reopens)


def open_hours(invoke, case, patch):
    makerspace, (start, end) = _open_day(case), case.bounds
    real = Decimal((end - start).total_seconds()) / Decimal(3600)  # 23 / 24 / 25
    assert invoke(makerspace, start - HOUR, end + HOUR) == real
    assert invoke(makerspace, start + HOUR, end) == real - 1
    assert invoke(makerspace, end, end + DAY) == 0


def _window_clock(case, patch, at):
    from django.utils import timezone
    from apps.makerspaces import profile_images
    patch.setattr(timezone, "now", lambda: at)
    patch.setattr(profile_images, "home_space", lambda user: case.space())


def activity_window(invoke, case, patch):
    account = NS(user=NS())
    for at, today in ((case.bounds[1] - EDGE, case.date), (case.bounds[1], case.date + DAY)):
        _window_clock(case, patch, at)
        start, end, zone = invoke(account, {})
        assert (end, start) == (today, today - timedelta(days=119)) and str(zone) == "America/New_York", at
        assert invoke(account, {"to": today.isoformat()})[1] == today
        assert _fails(lambda: invoke(account, {"to": (today + DAY).isoformat()}))  # a future day is refused
        assert _fails(lambda: invoke(account, {"from": (today - timedelta(days=120)).isoformat()}))
        assert not _fails(lambda: invoke(account, {"from": (today - timedelta(days=119)).isoformat()}))


def daily_activity(invoke, case, patch):
    from apps.makerspaces import profile_activity_public as module
    start, end = case.bounds
    seen = []

    def milestones(scope, lower, upper):
        seen.append((lower, upper))
        return [NS(record=index, occurred_at=at) for index, at in enumerate((start - EDGE, start, end - EDGE, end))
                if lower <= at < upper]

    _window_clock(case, patch, end - EDGE)
    source = NS(family="census", module="census", milestones=milestones)
    patch.setattr(module, "activity_sources", lambda: [source])
    patch.setattr(module, "scopes_for", lambda account: [NS(membership=NS(makerspace=case.space()))])
    patch.setattr(module, "module_enabled", lambda space, name: True)
    patch.setattr(module, "FAMILY_CONSENTS", {"census": "share"})
    account = NS(user=NS(), show_activity_graph=True, share=True)
    payload = invoke(account, {"from": case.date.isoformat(), "to": case.date.isoformat()})
    assert seen == [(start, end)], case.name  # [local midnight, next local midnight), not the UTC day
    assert [(row["date"], row["count"]) for row in payload["days"]] == [(case.date, 2)], case.name
    wide = invoke(account, {"from": (case.date - DAY).isoformat(), "to": case.date.isoformat()})
    assert [(row["date"], row["count"]) for row in wide["days"]] == [(case.date - DAY, 1), (case.date, 2)], case.name


_SCHEDULE = "bookings.services_schedule"
_PROFILE = "makerspaces.profile_activity_public"
_TABLE = ((_SCHEDULE, "enforce_opening_hours", enforce), (_SCHEDULE, "published_open_intervals", published),
          ("makerspaces.open_status", "open_status", status), ("operations.reports_machine_sessions", "open_hours", open_hours),
          (_PROFILE, "activity_window", activity_window), (_PROFILE, "daily_activity", daily_activity))
CASES = {key(module, name): callable_case(key(module, name), exercise) for module, name, exercise in _TABLE}
CASES[key("makerspaces.local_time", "_day_intervals.wall")] = CALENDAR[next(name for name in CALENDAR if name.endswith("local_time.py::_day_intervals"))]
DATABASE_CASES = set()
