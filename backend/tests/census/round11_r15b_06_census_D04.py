"""Round 15 lane B shard 06 (decisions 760, 898): the local-day label of report periods.

A report period is the space's LOCAL calendar day (the database truncates ``created_at`` in the tenant zone), and a report that spans several spaces combines them by that
local label, never by a UTC date. Expected values are literals built from the scenario's own date.

* ``reports_communications_ledgers._email`` / ``_inbox``  rows stored at ``start - 1us`` (previous local day), ``start`` and ``end - 1us`` (the day) and ``end`` (next day) land in exactly those buckets
* ``reports_mobile_devices._add``                         the period label is the date of the period instant itself (a New York midnight keeps the scenario's day)
* ``cloud_jobs.deadline.total_deadline``  the alarm is armed for ``deadline - monotonic`` seconds, never below 1 ms (a deadline already past still arms the minimum)
* ``org_report_de._group`` / ``combine_signups``          a New York midnight and a Tokyo midnight of the SAME local date are ONE group labelled with that date
"""
from collections import Counter
from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import make, tenants
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def _midnight(case, zone):
    return datetime.combine(case.date, datetime.min.time(), tzinfo=ZoneInfo(zone))


def _day_buckets(operation, maker, count_key):
    def exercise(invoke, case, patch):
        own = tenants(mk_world(case))[0]
        start, end = case.bounds
        for instant in (start - EDGE, start, end - EDGE, end):
            maker(own, instant)
        got = Counter()
        for row in invoke(own.space, "day", None):
            got[row["period"]] += row[count_key]
        assert dict(got) == {(case.date - DAY).isoformat(): 1, case.date.isoformat(): 2, (case.date + DAY).isoformat(): 1}, dict(got)
    return callable_case(operation, exercise)


def _email_maker(tenant, value):
    return make("apps.integrations.models_email.EmailLog", "created_at")(tenant, value)


def _inbox_maker(tenant, value):
    return make("apps.notifications.models_inbox.NotificationInboxRow", "created_at", user=lambda t, v: t.actor, feature="hardware_requests",
                event="submitted", event_key=lambda t, v: uuid4(), audience="staff")(tenant, value)


def _add(operation):
    def exercise(invoke, case, patch):
        records = []
        row = {"period": _midnight(case, "America/New_York"), "app_platform": "apple", "count": 3}
        invoke(records, type("S", (), {"pk": 1})(), None, "registrations", row)
        assert records[0]["period"] == case.date.isoformat() and records[0]["count"] == 3
        records.clear()
        invoke(records, type("S", (), {"pk": 1})(), None, "registrations", {**row, "period": case.date})
        assert records[0]["period"] == case.date.isoformat()
    return callable_case(operation, exercise)


def _group(operation):
    def exercise(invoke, case, patch):
        rows = [(1, [{"period": _midnight(case, "America/New_York"), "n": 1}]), (2, [{"period": _midnight(case, "Asia/Tokyo"), "n": 2}])]
        assert invoke(rows, ("period",), ("n",), limit=None) == [{"period": case.date.isoformat(), "n": 3}]
    return callable_case(operation, exercise)


def _signups(operation):
    def exercise(invoke, case, patch):
        def row(zone, registrations):
            return {"period": _midnight(case, zone), "event_id": 5, "registrations": registrations, "cumulative_registrations": registrations}
        rows = [(1, [row("America/New_York", 2)]), (2, [row("Asia/Tokyo", 3)])]
        assert invoke(rows, limit=None) == [{"period": case.date.isoformat(), "registrations": 5, "cumulative_registrations": 5}]
    return callable_case(operation, exercise)


def _total_deadline(operation):
    def exercise(invoke, case, patch):
        from types import SimpleNamespace as NS
        from apps.operations.cloud_jobs import deadline as module
        timers, clock = [], [100.0]
        fake = NS(setitimer=lambda which, seconds: timers.append(seconds), getitimer=lambda which: (0.0, 0.0), signal=lambda number, handler: None,
                  SIGALRM=14, ITIMER_REAL=0)
        patch.setattr(module, "signal", fake)
        patch.setattr(module, "time", NS(monotonic=lambda: clock[0]))
        for ahead, armed in ((5.0, 5.0), (0.002, 0.002), (0.001, 0.001), (0.0, 0.001), (-3.0, 0.001)):
            timers.clear()
            with invoke(clock[0] + ahead):
                pass
            assert len(timers) == 2 and abs(timers[0] - armed) < 1e-9 and timers[1] == 0, (ahead, timers)
    return callable_case(operation, exercise)


_L, _D, _O = "operations.reports_communications_ledgers", "operations.reports_mobile_devices", "operations.org_report_de"
CASES = {
    key(_L, "_email"): _day_buckets(key(_L, "_email"), _email_maker, "triggered_count"),
    key(_L, "_inbox"): _day_buckets(key(_L, "_inbox"), _inbox_maker, "inbox_created_count"),
    key(_D, "_add"): _add(key(_D, "_add")),
    key(_O, "_group"): _group(key(_O, "_group")),
    key(_O, "combine_signups"): _signups(key(_O, "combine_signups")),
    key("operations.cloud_jobs.deadline", "total_deadline"): _total_deadline(key("operations.cloud_jobs.deadline", "total_deadline")),
}
DATABASE_CASES = {key(_L, "_email"), key(_L, "_inbox")}
