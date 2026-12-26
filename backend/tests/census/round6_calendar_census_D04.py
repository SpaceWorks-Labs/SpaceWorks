"""Family proofs, round 6 (decision 627 completion): local-day rollovers, ISO weeks, month and
year periods, age/overdue date arithmetic and DST-day bucket floors.

Expected values are calendar literals (the space's New York day for each scenario), never the
function's own output. The families, with the contract each one pins:

* local day      - an instant belongs to the SPACE's local calendar day: start inclusive, end exclusive
* ISO week       - a nightly-backup week starts Monday 00:00 in the moment's own zone, across DST/year ends
* period key     - allowance periods are explicit UTC calendar months/years (documented in the module)
* overdue / age  - date-only comparisons: ``due_on < today`` and birthdays that do not exist (29 Feb)
* bucket floor   - local wall-clock floor measured from the local day's midnight
"""
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_boundaries import edge_probes
from tests.census.adapters.d04_points import Probe, point_adapter
from tests.census.scenarios_census_D04 import EDGE, key

NEW_YORK = ZoneInfo("America/New_York")
UTC = timezone.utc
DAY = timedelta(days=1)


def local_days(case, call, wrap=lambda day: day):
    """Start inclusive / end exclusive, one microsecond each side, for any ``call(at)`` binder."""
    start, end = case.bounds
    before, after = case.date - DAY, case.date + DAY
    yield from edge_probes(start, (Probe(expected=wrap(before)), Probe(expected=wrap(case.date)),
                                   Probe(expected=wrap(case.date))), call)
    yield from edge_probes(end, (Probe(expected=wrap(case.date)), Probe(expected=wrap(after)),
                                 Probe(expected=wrap(after))), call)


def financial_local_date(case, patch):
    space = case.space()
    yield from local_days(case, lambda at: {"makerspace": space, "on_date": at})
    yield Probe({"makerspace": space, "on_date": case.date}, case.date)  # a date passes through untouched


def stats_local_date(case, patch):
    space = case.space()
    yield from local_days(case, lambda at: {"makerspace": space, "instant": at})


def stats_span(case, patch):
    yield Probe({"makerspace": case.space(), "first": case.date, "last": case.date}, case.bounds)


def renewal_day(case, patch):
    space, (start, end) = case.space(), case.bounds
    for at in (start, case.now, end - EDGE):
        yield Probe({"makerspace": space, "now": at}, (case.date, start, end))


def plan_start(case, patch):
    space, (start, end) = case.space(), case.bounds
    for at, day in ((start - EDGE, case.date - DAY), (start, case.date), (end - EDGE, case.date), (end, case.date + DAY)):
        yield Probe({"makerspace": space, "starts_at": at}, at,
                    attributes={"year": day.year, "month": day.month, "day": day.day})


def event_day(case, patch):
    event = NS(timezone_name="America/New_York")
    yield from local_days(case, lambda at: {"event": NS(starts_at=at, **vars(event))})


def minors_today(case, patch):
    from apps.makerspaces import minors

    space = case.space()

    def bind(at):
        patch.setattr(minors.timezone, "now", lambda: at)
        return {"makerspace": space}

    yield from local_days(case, bind)


def minors_age(case, patch):
    born = case.date.replace(year=case.date.year - 20).isoformat()
    # The twentieth birthday is the scenario day itself: the day before is 19, the day itself 20.
    yield Probe({"born_iso": born, "today": case.date - DAY}, 19)
    yield Probe({"born_iso": born, "today": case.date}, 20)
    yield Probe({"born_iso": born, "today": case.date + DAY}, 20)
    for today, years in ((date(2023, 2, 28), 22), (date(2023, 3, 1), 23), (date(2024, 2, 28), 23), (date(2024, 2, 29), 24)):
        yield Probe({"born_iso": "2000-02-29", "today": today}, years)  # a leap-day birthday
    for today, years in ((date(2023, 12, 31), 23), (date(2024, 1, 1), 24)):
        yield Probe({"born_iso": "2000-01-01", "today": today}, years)
    for today, years in ((date(2024, 12, 30), 23), (date(2024, 12, 31), 24)):
        yield Probe({"born_iso": "2000-12-31", "today": today}, years)


def iso_week_start(case, patch):
    weeks = {  # (Monday that starts the week, Sunday of that week, next Monday) in New York
        "spring": ((2024, 3, 4), (2024, 3, 10), (2024, 3, 11)),
        "fall": ((2024, 10, 28), (2024, 11, 3), (2024, 11, 4)),
        "month_end": ((2024, 1, 29), (2024, 2, 4), (2024, 2, 5)),
        "leap_end": ((2024, 2, 26), (2024, 3, 3), (2024, 3, 4)),
        "year_end": ((2024, 12, 30), (2025, 1, 5), (2025, 1, 6)),
    }
    monday, sunday, following = (datetime(*parts, tzinfo=NEW_YORK) for parts in weeks[case.name])
    last_tick = datetime(sunday.year, sunday.month, sunday.day, 23, 59, 59, 999999, tzinfo=NEW_YORK)
    yield Probe({"moment": monday}, monday)
    yield Probe({"moment": last_tick}, monday)
    yield Probe({"moment": following}, following)
    yield Probe({"moment": monday + timedelta(hours=13, minutes=5, seconds=9)}, monday)


def period_boundaries(case, patch):
    def at(*parts):
        return datetime(*parts, tzinfo=UTC).astimezone(NEW_YORK)  # supplied in New York, accounted in UTC

    for moment, month, year in (
        (at(2024, 1, 31, 23, 59, 59, 999999), "2024-01", "2024"),
        (at(2024, 2, 1, 0, 0), "2024-02", "2024"),
        (at(2024, 12, 31, 23, 59, 59, 999999), "2024-12", "2024"),
        (at(2025, 1, 1, 0, 0), "2025-01", "2025"),
    ):
        yield Probe({"period": "monthly", "at": moment}, month)
        yield Probe({"period": "yearly", "at": moment}, year)
    yield Probe({"period": "none", "at": at(2024, 6, 1, 0, 0)}, "all")


def period_ends(case, patch):
    def at(*parts):
        return datetime(*parts, tzinfo=UTC).astimezone(NEW_YORK)

    for moment, month_end in (
        (at(2024, 1, 31, 23, 59, 59, 999999), "2024-02-01T00:00:00+00:00"),
        (at(2024, 2, 29, 23, 59, 59, 999999), "2024-03-01T00:00:00+00:00"),  # leap February
        (at(2024, 12, 31, 23, 59, 59, 999999), "2025-01-01T00:00:00+00:00"),
        (at(2025, 2, 28, 12, 0), "2025-03-01T00:00:00+00:00"),
    ):
        yield Probe({"period": "monthly", "at": moment}, month_end)
    yield Probe({"period": "yearly", "at": at(2024, 12, 31, 23, 59, 59, 999999)}, "2025-01-01T00:00:00+00:00")
    yield Probe({"period": "none", "at": at(2024, 6, 1, 0, 0)}, "")


def invoice_overdue(case, patch):
    from apps.managed_hosting.models import HostingInvoice

    open_invoice = NS(status=HostingInvoice.Status.OPEN, due_on=case.date)
    # ``due_on < today``: due on the scenario day is NOT yet overdue, the next day is.
    for today, overdue in ((case.date - DAY, False), (case.date, False), (case.date + DAY, True)):
        yield Probe({"invoice": open_invoice, "today": today}, overdue)
    for status in set(HostingInvoice.Status.values) - {HostingInvoice.Status.OPEN}:
        yield Probe({"invoice": NS(status=status, due_on=case.date), "today": case.date + 40 * DAY}, False)


def bucket_floor(case, patch):
    def local(*parts):
        return datetime(*parts, tzinfo=NEW_YORK)

    yield Probe({"local": local(2024, 3, 10, 3, 30), "window": 60}, local(2024, 3, 10, 3, 0))  # spring-forward day
    yield Probe({"local": local(2024, 11, 3, 13, 47), "window": 15}, local(2024, 11, 3, 13, 45))  # fall-back day
    yield Probe({"local": local(2024, 2, 29, 0, 0), "window": 60}, local(2024, 2, 29, 0, 0))
    yield Probe({"local": local(2024, 12, 31, 23, 59, 59), "window": 1440}, local(2024, 12, 31, 0, 0))
    yield Probe({"local": local(2024, 1, 31, 23, 59, 59, 999999), "window": 30}, local(2024, 1, 31, 23, 30))


def ambiguous_deadline(case, patch):
    start, end = case.bounds
    noon = start + timedelta(hours={"spring": 11, "fall": 13}.get(case.name, 12))
    event = NS(timezone_name="America/New_York")
    minute = timedelta(minutes=1)
    for instant, warning in ((start, True), (start + EDGE, False), (start - minute, False), (start + minute, False),
                             (noon, True), (noon - minute, False), (noon + minute, False), (end, True)):
        yield Probe({"event": event, "stage": NS(deadline=instant)}, "ambiguous_deadline_time" if warning else None)
    yield Probe({"event": event, "stage": NS(deadline=None)}, None)


CASES = {key(module, name): point_adapter(key(module, name), witnesses) for module, name, witnesses in (
    ("makerspaces.financial_year", "_local_date", financial_local_date),
    ("inventory.public_stats_period", "_local_date", stats_local_date),
    ("inventory.public_stats_period", "_span", stats_span),
    ("makerspaces.membership_renewal_desk", "_day_bounds", renewal_day),
    ("makerspaces.membership_plan_services", "_local_start", plan_start),
    ("events.answer_derivations.dates", "event_date", event_day),
    ("makerspaces.minors", "_local_today", minors_today),
    ("makerspaces.minors", "years_since", minors_age),
    ("backup.retention", "_week_start", iso_week_start),
    ("bookings.organization_hours", "period_key", period_boundaries),
    ("bookings.organization_hours", "period_ends_at", period_ends),
    ("managed_hosting.billing", "is_overdue", invoice_overdue),
    ("events.programme.analytics_timeline", "bucket_start", bucket_floor),
    ("events.submissions.stage_projection", "deadline_warning", ambiguous_deadline),
)}
