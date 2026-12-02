"""Round 15 lane A shard 07 (decisions 760, 898): event-local days and a member's personal quiet hours.

Every expectation is computed independently from the scenario instants and ``zoneinfo``, never from the code under test:

* ``events.programme.analytics_timeline.signups_by_day``  a sign-up created one microsecond before the New York midnight counts on the scenario day, one created AT the midnight on the next local day
  (never the UTC date), in the event's own time zone
* ``events.programme.analytics_extras.arrivals``  first check-ins are bucketed into 15-minute windows measured from the LOCAL day's midnight: 23:59:59.999999 sits in the 23:45 window of the scenario day,
  the next local midnight in the 00:00 window of the next day
* ``integrations.notification_personal_quiet.until``  a 22:00-07:00 personal quiet window (member's own zone) is inside from 22:00 inclusive to 07:00 exclusive and ends at the next 07:00 LOCAL wall time,
  whatever the UTC offset on that day
"""
from datetime import datetime, time, timedelta, timezone as dt_timezone
from types import SimpleNamespace as NS
from unittest import mock
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world, stamp
from tests.census.round11_r5_world_census_D04 import make, tenants
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import EDGE, key

DAY, HOUR = timedelta(days=1), timedelta(hours=1)
NY = ZoneInfo("America/New_York")


def _event(tenant, value):
    return make("apps.events.models.Event", "ends_at", status="published", starts_at=lambda t, v: v - HOUR, timezone_name="America/New_York")(tenant, value)


def signups(invoke, case, patch):
    from apps.events.models import EventRegistration
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    event = _event(own, end)
    for moment in (end - EDGE, end):
        row = fill(EventRegistration, own.ctx, event=event, member=new_user("r15a"), status="registered", is_crew=False, email="r15a-" + uuid4().hex[:10] + "@example.test")
        stamp(row, created_at=moment)
    assert invoke(event) == [{"day": case.date, "count": 1}, {"day": case.date + DAY, "count": 1}], case.name


def arrivals(invoke, case, patch):
    from apps.events.models import EventRegistration
    from apps.events.models_attendance import EventCheckInEvent
    end = case.bounds[1]
    own = tenants(mk_world(case))[0]
    event = _event(own, end)
    for moment in (end - EDGE, end):
        registration = fill(EventRegistration, own.ctx, event=event, member=new_user("r15a"), status="registered", is_crew=False, email="r15a-" + uuid4().hex[:10] + "@example.test")
        fill(EventCheckInEvent, own.ctx, makerspace=own.space, event=event, registration=registration, source="qr", actor=own.actor, attended_at=moment)
    timeline, methods, window = invoke(event)
    assert window == 15, case.name
    starts = [(row["window_start"], row["count"]) for row in timeline]
    assert starts == [(datetime.combine(case.date, time(23, 45), tzinfo=NY), 1), (datetime.combine(case.date + DAY, time(0, 0), tzinfo=NY), 1)], (case.name, starts)
    assert sum(row["count"] for row in methods) == 2, case.name


def _local(day, wall):
    return datetime.combine(day, wall, tzinfo=NY)


def quiet_until(invoke, case, patch):
    schedule = {"start": "22:00", "end": "07:00", "timezone": "America/New_York"}
    envelope = NS(stream="", event="census.event", makerspace=NS(pk=1), recipient=NS(pk=1), feature="census")
    morning = _local(case.date + DAY, time(7, 0)).astimezone(dt_timezone.utc)
    evening = _local(case.date, time(22, 0))
    probes = ((evening - EDGE, None), (evening, morning), (_local(case.date + DAY, time(7, 0)) - EDGE, morning), (_local(case.date + DAY, time(7, 0)), None))
    with mock.patch("apps.integrations.security_purpose.designated", return_value=False), \
            mock.patch("apps.integrations.dispatch_policy.never_deferred", return_value=False), \
            mock.patch("apps.integrations.notification_personal_policy.preference_for", return_value=NS(quiet_hours=schedule)), \
            mock.patch("apps.integrations.quiet_hours.quiet_until", return_value=None):
        for now, expected in probes:
            got = invoke(envelope, "sms", now.astimezone(dt_timezone.utc))
            assert got == expected, (case.name, now, got, expected)
        assert invoke(envelope, "in_app", evening) is None


_T, _X, _Q = "events.programme.analytics_timeline", "events.programme.analytics_extras", "integrations.notification_personal_quiet"
CASES = {
    key(_T, "signups_by_day"): callable_case(key(_T, "signups_by_day"), signups),
    key(_X, "arrivals"): callable_case(key(_X, "arrivals"), arrivals),
    key(_Q, "until"): callable_case(key(_Q, "until"), quiet_until),
}
DATABASE_CASES = {key(_T, "signups_by_day"), key(_X, "arrivals")}
