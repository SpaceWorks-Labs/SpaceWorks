"""Round 8 (CENSUS-CLOSE): report-window and printed-date readers under the five New York boundary scenarios.

A calendar report range remembers the dates it was built from, so a tenant's local midnight is never read
back as the UTC day (the bug for every zone ahead of UTC, and for an exclusive end read with `lte`).
Expected values are literals built from the scenario's date and independent UTC midnights.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import EDGE, instant, key

DAY = timedelta(days=1)


def utc_midnight(day):
    return instant(day.isoformat() + "T00:00Z")


def calendar(case, *, labels=True, tenant=True):
    from apps.operations.report_date_ranges import CalendarDateRange
    bounds = case.bounds if tenant else (utc_midnight(case.date), utc_midnight(case.date + DAY))
    return CalendarDateRange(bounds, (case.date, case.date + DAY) if labels else None)


def range_days_cases(case, patch):
    labels = (case.date, case.date + DAY)
    yield Probe({"date_range": calendar(case)}, labels)  # tenant local bounds keep the typed dates
    yield Probe({"date_range": calendar(case, tenant=False)}, labels)
    yield Probe({"date_range": None}, (None, None))
    open_end = calendar(case)
    open_end.labels = (case.date, None)
    yield Probe({"date_range": open_end}, (case.date, None))
    day = case.date
    yield Probe({"date_range": (utc_midnight(day), utc_midnight(day + DAY))}, (day, day + DAY))  # rolling UTC instants
    yield Probe({"date_range": (utc_midnight(day), utc_midnight(day) + timedelta(hours=12))}, (day, day + DAY))
    yield Probe({"date_range": (None, utc_midnight(day))}, (None, day))


def finance_window_cases(case, patch):
    space, (start, end) = case.space(), case.bounds
    yield Probe({"space": space, "date_range": calendar(case)}, (start, end))
    yield Probe({"space": space, "date_range": calendar(case, tenant=False)}, (start, end))  # parsed before the tenant
    yield Probe({"space": space, "date_range": None}, (None, None))
    rolling = (start + timedelta(hours=1), end - timedelta(hours=1))
    yield Probe({"space": space, "date_range": rolling}, rolling)


def calendar_range_cases(case, patch):
    from apps.operations.report_date_ranges import CalendarDateRange
    space, (start, end) = case.space(), case.bounds
    yield Probe({"date_range": calendar(case), "space": space}, (start, end))  # NY midnights of the typed dates
    yield Probe({"date_range": calendar(case)}, (utc_midnight(case.date), utc_midnight(case.date + DAY)))
    rolling = (start, end - EDGE)
    yield Probe({"date_range": rolling, "space": space}, rolling)
    yield Probe({"date_range": CalendarDateRange((None, end), (None, case.date + DAY)), "space": space}, (None, end))


def period_cases(case, patch):
    space, (start, end) = case.space(), case.bounds
    monday = case.date - timedelta(days=case.date.weekday())
    yield Probe({"at": end - EDGE, "grain": "day", "space": space}, case.date.isoformat())
    yield Probe({"at": end, "grain": "day", "space": space}, (case.date + DAY).isoformat())
    yield Probe({"at": end - EDGE, "grain": "week", "space": space}, monday.isoformat())
    yield Probe({"at": end - EDGE, "grain": "month", "space": space}, case.date.replace(day=1).isoformat())
    yield Probe({"at": end - EDGE, "grain": "day"}, (end - EDGE).astimezone(utc()).date().isoformat())  # space-less: UTC day


def utc():
    from datetime import timezone
    return timezone.utc


def community_period_cases(case, patch):
    yield Probe({"date_range": calendar(case), "grain": "day"}, case.date)
    yield Probe({"date_range": calendar(case), "grain": "month"}, case.date.replace(day=1))
    yield Probe({"date_range": None, "grain": "day"}, None)
    yield Probe({"date_range": (None, case.bounds[1]), "grain": "day"}, None)


def from_dates_cases(case, patch):
    space, (start, end) = case.space(), case.bounds
    labels = (case.date, case.date + DAY)
    yield Probe({"start": case.date, "end": case.date, "makerspace": space}, (start, end), attributes={"labels": labels})
    yield Probe({"start": case.date, "end": None, "makerspace": space}, (start, None),
                attributes={"labels": (case.date, None)})
    yield Probe({"start": None, "end": case.date, "makerspace": space}, (None, end),
                attributes={"labels": (None, case.date + DAY)})
    yield Probe({"start": None, "end": None, "makerspace": space}, None)


def fmt_date_cases(case, patch):
    start, end = case.bounds
    space = case.space()
    day = f"{case.date.day} {case.date:%b %Y}"
    following = case.date + DAY
    yield Probe({"value": end - EDGE, "makerspace": space}, day)  # 23:59 local is still the scenario day
    yield Probe({"value": end, "makerspace": space}, f"{following.day} {following:%b %Y}")
    yield Probe({"value": case.now, "makerspace": space, "month_only": True}, f"{case.date:%b %Y}")
    yield Probe({"value": case.date, "makerspace": space}, day)  # a plain date is already a calendar day
    yield Probe({"value": None, "makerspace": space}, "")


def achievement_row_cases(case, patch):
    end = case.bounds[1]
    event = NS(title="Census hack", makerspace=NS(name="Census space"), timezone_name="America/New_York")
    expected = {"kind": "award", "event_title": "Census hack", "verified_by": "Census space"}
    yield Probe({"kind": "award", "event": event, "when": end - EDGE}, {**expected, "occurred_on": case.date.isoformat()})
    yield Probe({"kind": "award", "event": event, "when": end},
                {**expected, "occurred_on": (case.date + DAY).isoformat()})


_WITNESSES = (
    ("operations.report_date_ranges", "range_days", range_days_cases),
    ("operations.reports_finance_sources", "finance_window", finance_window_cases),
    ("operations.reports_j_common", "calendar_range", calendar_range_cases),
    ("operations.reports_j_common", "period", period_cases),
    ("makerspaces.reports_community", "_period", community_period_cases),
    ("operations.views_report_helpers", "date_range_from_dates", from_dates_cases),
    ("card_designs.holders_member", "fmt_date", fmt_date_cases),
    ("makerspaces.profile_achievements", "_row", achievement_row_cases),
)
CASES = {key(module, name): point_adapter(key(module, name), witnesses) for module, name, witnesses in _WITNESSES}
