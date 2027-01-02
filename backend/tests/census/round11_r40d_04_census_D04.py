"""Lot D, shard 04: report, export and schedule limits, no database."""
from collections import namedtuple
from contextlib import nullcontext
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace as NS

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import Rows
from tests.census.scenarios_census_D04 import EDGE
from tests.census.round11_r40a_00_census_D04 import no_db, nothing

HOUR = timedelta(hours=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _drain(seen):
    def pick(_result):
        got = list(seen)
        seen.clear()
        return got
    return pick


def delivery_link(case, patch):
    """The file lives at least as long as the newest link to it."""
    from apps.integrations import delivery_content
    from apps.operations import (report_delivery_mail as module, report_delivery_storage, report_schedule_reach,
                                 report_schedule_rules, report_schedule_services)
    from django.conf import settings
    now = case.bounds[1]
    freeze(patch, now)
    no_db(patch)
    patch.setattr(module, "lock_makerspaces", nothing)  # the space lock that keeps the file has its own tests
    patch.setattr(settings, "REPORT_DELIVERY_URL_TTL_SECONDS", 3600, raising=False)
    patch.setattr(report_schedule_services, "_skip_reason", lambda *a: "")
    patch.setattr(report_schedule_reach, "reach_matches", lambda *a: True)
    patch.setattr(report_schedule_rules, "recipient_emails", lambda *a: ["a@x.test"])
    patch.setattr(report_delivery_storage, "signed_download_url", lambda *a: "u")
    patch.setattr(delivery_content, "render", lambda *a, **k: None)
    patch.setattr(module, "REPORT_REGISTRY", {"k": NS()})
    patch.setattr(module, "override_for", lambda **k: nullcontext())
    patch.setattr(module, "_title", lambda schedule: "t")
    ends = now + HOUR
    schedule = NS(report_key="k", is_active=True, created_by="c", format="csv",
                  makerspace=NS(name="n", timezone="America/New_York"))
    log = NS(source_id=1, makerspace_id=123, to_email="A@x.test", subject="s")
    for had, wanted in ((ends - EDGE, ends), (ends, ends), (ends + EDGE, ends + EDGE)):
        def delivery(pk, space=123, had=had):
            return NS(pk=pk, object_key="o", expires_at=had, schedule=NS(**{**vars(schedule), "makerspace_id": space}),
                      created_at=now)

        own, other = delivery(1), delivery(2, 999)
        patch.setattr(module.ReportDelivery, "objects", Rows([own, other]))
        yield (log,), {}, (True, wanted, had), lambda got, own=own, other=other: (got, own.expires_at,
                                                                                  other.expires_at)


def workbook_times(case, patch):
    """A time in a cell is the space's wall clock."""
    from apps.operations import report_exports as module
    sheets = []

    class Book:
        def __init__(self, write_only):
            pass

        def create_sheet(self, name):
            sheets.append([])
            return NS(append=sheets[-1].append)

        def save(self, output):
            pass

    patch.setattr(module, "Workbook", Book)

    class Provenance(dict):
        timezone = "America/New_York"

    def pick(_result):
        got = sheets[0][0][0]
        sheets.clear()
        return got

    day = case.date
    for value, wanted in ((case.bounds[1] - EDGE, datetime(day.year, day.month, day.day, 23, 59, 59, 999999)),
                          (case.bounds[1], datetime.combine(day + DAY, datetime.min.time())),
                          (case.bounds[0], datetime.combine(day, datetime.min.time()))):
        yield (None, [[value]]), {"provenance": Provenance()}, wanted, pick


def report_window(case, patch):
    """The last day asked for is the day before the exclusive end."""
    from apps.operations import report_request_contract as module
    from apps.operations.report_date_ranges import CalendarDateRange
    seen = []
    patch.setattr(module, "validate_report_dates", lambda start, end, key=None: seen.append((start, end)))
    day = case.date
    local = CalendarDateRange((None, None), labels=(day, day + DAY))
    yield (local,), {}, [(day, day)], _drain(seen)
    start = datetime(day.year, day.month, day.day, tzinfo=UTC)
    for end, last in ((start + DAY - EDGE, day), (start + DAY, day), (start + DAY + EDGE, day + DAY)):
        yield ((start, end),), {}, [(day, last)], _drain(seen)
    yield (None,), {}, [(None, None)], _drain(seen)


def rollup_bounds(case, patch):
    for at, bounds in ((case.bounds[1] - EDGE, case.bounds), (case.bounds[0], case.bounds)):
        yield ("America/New_York", at), {}, bounds, None
    yield ("America/New_York", case.bounds[1]), {}, case.bounds[1], lambda got: got[0]


def rollup_date(case, patch):
    for at, day in ((case.bounds[1] - EDGE, case.date), (case.bounds[1], case.date + DAY),
                    (case.bounds[0] - EDGE, case.date - DAY)):
        yield ("America/New_York", at), {}, day, None


def previous_month(case, patch):
    """The month before the one the space is in, on its own calendar."""
    first = (case.date + DAY).replace(day=1)
    start = datetime.combine(first, datetime.min.time(), tzinfo=UTC)
    # New York midnight of the first is 04:00 or 05:00 UTC.
    offset = 4 if first.month in (4, 5, 6, 7, 8, 9, 10, 11) else 5
    midnight = start + timedelta(hours=offset)
    for now, month_of in ((midnight - EDGE, first - DAY), (midnight, first)):
        last = month_of.replace(day=1) - DAY
        yield (case.space(), now), {}, (last.replace(day=1), last), None


def audit_stops_now(case, patch):
    """A streamed file stops at the instant it starts, and holds only this space's rows."""
    from apps.operations import reports_audit as module
    patch.setattr(module, "_audit_records", lambda rows, _session: list(rows))
    patch.setattr(module, "ReportResult", lambda fields, rows, *meta: [r.pk for r in rows])
    end = case.bounds[1]
    freeze(patch, end)

    def row(pk, at, space=123):
        return NS(pk=pk, makerspace_id=space, created_at=at)

    patch.setattr(module.AuditLog, "objects", Rows([
        row(1, end - EDGE), row(2, end), row(3, end + EDGE), row(4, end - EDGE, 999)]))
    yield (123,), {"stream": True}, [2, 1], None
    yield (123,), {"date_range": (end, end + EDGE)}, [2], None
    yield (123,), {"date_range": (end - EDGE, end)}, [1], None


def booking_periods(case, patch):
    """The window is judged in the space's own days; one local day is one bucket."""
    from apps.operations import report_request_contract
    from apps.operations import reports_booking_trends as module
    seen = []
    patch.setattr(report_request_contract, "validate_report_window", lambda window, key=None: seen.append(window))
    start, end = case.bounds

    def pick(result):
        got = [(window[0].date(), window[0].hour, window[1].date(), window[1].hour) for window in seen]
        seen.clear()
        return len(result), result[0][1:], result[-1][2], got

    day = case.date
    yield (case.space(), (start, end), "day", []), {}, \
        (1, (start, end), end, [(day, 0, day + DAY, 0)]), pick


def month_to_now(case, patch):
    """With no dates, the report runs from the first of the space's month to now."""
    from apps.operations import reports_cards as module
    patch.setattr(module.Makerspace, "objects", Rows([NS(pk=123, timezone="America/New_York")]))
    end = case.bounds[1]
    for now, day in ((end - EDGE, case.date), (end, case.date + DAY)):
        first = day.replace(day=1)
        yield (123, now), {}, ((first, day + DAY), now, first), \
            lambda got: (got.labels, got[1], got[0].date())


def cash_in_hand(case, patch):
    """Money counts before the end instant; a hand-over counts on its day up to the end's last instant."""
    from apps.operations import reports_cash_in_hand as module
    from apps.payments import unit_payer_scope
    from apps.payments.cash_handover import REFERENCE_PREFIX, SOURCE_KIND
    from apps.payments.models import ManualSettlement, Refund
    from apps.payments.models_ledger_entries import LedgerEntry
    patch.setattr(unit_payer_scope, "payer_user_ids", lambda *a: None)
    space = case.space()
    end = case.bounds[1]

    def receipt(at, amount, where=space):
        return NS(payment=NS(makerspace=where), method="cash", amended_by=None, received_at=at, recorded_by_id=1,
                  currency="usd", amount=amount)

    patch.setattr(ManualSettlement, "objects", Rows([
        receipt(end - EDGE, 1), receipt(end, 10), receipt(end - EDGE, 100, "other")]))
    patch.setattr(Refund, "objects", Rows([
        NS(payment=NS(makerspace=space), provider="manual", method="cash", status="succeeded", amended_by=None,
           refunded_at=at, created_by_id=1, currency="usd", amount=amount)
        for at, amount in ((end - EDGE, 2), (end, 20))]))
    patch.setattr(LedgerEntry, "objects", Rows([
        NS(makerspace=space, source_kind=SOURCE_KIND, voided_at=None, reference=f"{REFERENCE_PREFIX}1",
           entry_date=day, currency="usd", amount=amount)
        for day, amount in ((case.date, 4), (case.date + DAY, 40))]))
    yield (space, end), {}, (1, 2, 4), \
        lambda table: tuple(table[(1, "usd")][k] for k in ("received_cash", "refunded_cash", "handed_over"))


def machine_day(case, patch):
    """A job belongs to the window it touches; one still running is drawn up to now."""
    from apps.machines import role_scope
    from apps.machines.models import MachineServiceRequest
    from apps.operations import schedule as module
    low, high = case.bounds
    patch.setattr(module.rbac, "scope_by_makerspace", lambda actor, rows=None, *_rest, **_more: rows)
    patch.setattr(role_scope, "scoped_service_requests", lambda actor, rows, spaces: rows)
    patch.setattr(module, "entry", lambda kind, module_key, pk, title, start, end, *a, **k: (pk, end))
    running = MachineServiceRequest.Status.IN_PROGRESS
    space = case.space()

    def job(pk, started, completed, status="completed", where=space):
        return NS(pk=pk, makerspace=where, started_at=started, completed_at=completed, status=status)

    patch.setattr(MachineServiceRequest, "objects", Rows([
        job(1, low - HOUR, low - EDGE), job(2, low - HOUR, low), job(3, low, low), job(4, low - HOUR, low + EDGE),
        job(5, high - EDGE, high), job(6, high, high + HOUR), job(7, low, None), job(8, low - EDGE, None),
        job(9, low - DAY, None, running), job(10, low, low, where="other")]))
    for now in _around(case):
        freeze(patch, now)
        yield ("actor", space, low, high), {}, {3: low, 4: low + EDGE, 5: high, 7: low, 9: now}, dict


def next_month(case, patch):
    """The monthly counts start again with the UTC month."""
    from apps.operations import scheduled_skip_notices as module
    patch.setattr(module, "clock_text", lambda zone, at: (zone, at))
    first = datetime(case.date.year, case.date.month, 1, tzinfo=UTC)
    following = (first + timedelta(days=32)).replace(day=1)
    after = (following + timedelta(days=32)).replace(day=1)
    for now, wanted in ((following - EDGE, following), (following, after), (following + EDGE, after)):
        patch.setattr(module, "datetime", NS(now=lambda tz, now=now: now))
        yield (NS(timezone="z"),), {}, ("z", wanted), None


def delivery_kept(case, patch):
    """A delivered file is gone from its expiry instant."""
    end = case.bounds[1]
    freeze(patch, end)
    for expires, kept in ((end - EDGE, False), (end, False), (end + EDGE, True), (None, True)):
        yield (NS(object_key="k", expires_at=expires),), {}, kept, None
    yield (NS(object_key="", expires_at=None),), {}, False, None


def first_run(case, patch):
    """A new schedule with no first run asked for is due at once, at the exact instant of saving."""
    from apps.operations import report_request_contract, report_sources, report_subjects
    from apps.operations import serializers_report_schedules as module
    definition = NS(platform_only=False, exportable=True, required_modules=(), schedulable=True,
                    allowed_formats=("csv",), grains=("day",), required_action="a")
    patch.setattr(module, "REPORT_REGISTRY", {"k": definition})
    patch.setattr(module, "allowed_report_filters", lambda key: set())
    patch.setattr(module, "validate_condition", lambda condition, definition: {})
    patch.setattr(report_request_contract, "validate_report_dates", lambda *a: None)
    patch.setattr(report_subjects, "reject_aggregate", lambda filters: None)
    patch.setattr(report_sources, "require_source", lambda *a: None)
    serializer = module.ReportScheduleSerializer(context={"makerspace": "m"})
    for at in _around(case):
        freeze(patch, at)
        base = {"report_key": "k", "recipient_emails": ["a@x.test"]}
        yield (serializer, dict(base)), {}, at, lambda got: got["next_run_at"]
        yield (serializer, {**base, "next_run_at": case.bounds[0]}), {}, case.bounds[0], \
            lambda got: got["next_run_at"]


def readiness_kept(case, patch):
    """A good encryption check is trusted for sixty monotonic seconds, then asked again."""
    from apps.encryption import readiness
    from apps.operations import views_health as module
    asked, clock = [], [100.0]
    patch.setattr(module, "monotonic", lambda: clock[0])
    patch.setattr(module, "_encryption_ready_until", 0.0)
    patch.setattr(readiness, "assert_ready", lambda: asked.append(clock[0]))
    assert module.ENCRYPTION_READY_SECONDS == 60
    for at, wanted in ((100.0, [100.0]), (159.999, []), (160.0, [160.0])):
        clock[0] = at

        def pick(_result):
            return _drain(asked)(_result)

        yield (), {}, wanted, pick


CASES = register((
    ("operations.report_delivery_mail", "prepare", delivery_link),
    ("operations.report_exports", "write_xlsx", workbook_times),
    ("operations.report_request_contract", "validate_report_window", report_window),
    ("operations.report_rollup_zones", "day_bounds", rollup_bounds),
    ("operations.report_rollup_zones", "local_date", rollup_date),
    ("operations.report_schedule_services", "_previous_month", previous_month),
    ("operations.reports_audit", "build_audit_trail", audit_stops_now),
    ("operations.reports_booking_trends", "resource_periods", booking_periods),
    ("operations.reports_cards", "_this_month", month_to_now),
    ("operations.reports_cash_in_hand", "_collectors", cash_in_hand),
    ("operations.schedule", "_machine_jobs", machine_day),
    ("operations.scheduled_skip_notices", "_next_month", next_month),
    ("operations.serializers_report_schedules", "ReportDeliverySerializer._kept", delivery_kept),
    ("operations.serializers_report_schedules", "ReportScheduleSerializer.validate", first_run),
    ("operations.views_health", "_assert_encryption_ready", readiness_kept),
))
