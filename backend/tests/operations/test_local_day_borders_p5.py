"""What ended exactly at local midnight belongs to the day before: the Schedule's machine jobs (as `falls_within`
has it for events) and the cash-in-hand hand-overs. Database-free: the real functions, over rows held in memory.

Zones west of UTC, and nights when a day is 23, 24 or 25 hours long or starts at 01:00 (Santiago)."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.makerspaces.local_time import falls_within, local_day_bounds

US = timedelta(microseconds=1)
DAYS = [
    ("America/New_York", date(2026, 3, 8)), ("America/New_York", date(2026, 3, 9)),
    ("America/New_York", date(2026, 11, 1)), ("America/New_York", date(2026, 11, 2)),
    ("America/Santiago", date(2026, 9, 6)), ("America/Santiago", date(2026, 9, 7)),
    ("Pacific/Honolulu", date(2026, 7, 15)), ("Asia/Kolkata", date(2026, 7, 15)),
]
LOOKUPS = {"gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b,
           "lte": lambda a, b: a <= b, "isnull": lambda a, b: (a is None) is b, "exact": lambda a, b: a == b}


def matches(q, row):
    """Evaluate a Q over a dict, with SQL's rule that a comparison with NULL is never true."""
    def one(child):
        if not isinstance(child, tuple):
            return matches(child, row)
        key, wanted = child
        field, _, lookup = key.partition("__")
        lookup = lookup or "exact"
        value = row[field]
        return False if value is None and lookup != "isnull" else LOOKUPS[lookup](value, wanted)

    results = [one(child) for child in q.children]
    result = any(results) if q.connector == "OR" else all(results)
    return not result if q.negated else result


class Jobs:
    def __init__(self):
        self.q = None

    def filter(self, q):
        self.q = q
        return self

    def order_by(self, *_fields):
        return []


@pytest.mark.parametrize("zone,day", DAYS)
def test_a_finished_machine_job_belongs_to_the_same_days_as_an_event(monkeypatch, zone, day):
    from apps.machines import role_scope
    from apps.machines.models import MachineServiceRequest
    from apps.operations import schedule

    low, high = local_day_bounds(SimpleNamespace(timezone=zone), day)
    jobs = Jobs()
    monkeypatch.setattr(MachineServiceRequest, "objects", SimpleNamespace(filter=lambda **kw: jobs))
    monkeypatch.setattr(role_scope, "scoped_service_requests", lambda *args: jobs)
    monkeypatch.setattr(schedule.rbac, "scope_by_makerspace", lambda actor, query=None, *_rest, **_more: query)
    schedule._machine_jobs(object(), SimpleNamespace(pk=1, timezone=zone), low, high)
    hour = timedelta(hours=1)
    rows = {
        "ended just before midnight": (low - hour, low - US),
        "ended at midnight": (low - hour, low),
        "ended just after midnight": (low - hour, low + US),
        "no length, at midnight": (low, low),
        "no length, just before": (low - US, low - US),
        "starts just before the next midnight": (high - US, high + hour),
    }
    for name, (started_at, completed_at) in rows.items():
        job = {"started_at": started_at, "completed_at": completed_at, "status": "completed"}
        event = {"starts_at": started_at, "ends_at": completed_at}
        assert matches(jobs.q, job) is matches(falls_within(low, high), event), name
    listed = {name for name, (s, c) in rows.items()
              if matches(jobs.q, {"started_at": s, "completed_at": c, "status": "completed"})}
    assert listed == {"ended just after midnight", "no length, at midnight", "starts just before the next midnight"}


class Money:
    """A manager whose rows are (date of a hand-over, amount); only the date filter narrows them."""

    def __init__(self, rows):
        self.rows = rows

    def filter(self, **lookups):
        rows = self.rows
        for key, wanted in lookups.items():
            field, _, lookup = key.rpartition("__")
            if field == "entry_date":
                rows = [row for row in rows if LOOKUPS[lookup](row[0], wanted)]
        return Money(rows)

    def values_list(self, *_fields):
        return [("collector:7", "INR", amount) for _day, amount in self.rows]


def handed_over(monkeypatch, space, end, rows):
    from apps.operations import reports_cash_in_hand as report
    from apps.payments import unit_payer_scope
    from apps.payments.models import ManualSettlement, Refund
    from apps.payments.models_ledger_entries import LedgerEntry

    nothing = SimpleNamespace(filter=lambda **kw: nothing, values_list=lambda *f: [])
    monkeypatch.setattr(unit_payer_scope, "payer_user_ids", lambda *args: None)
    monkeypatch.setattr(ManualSettlement, "objects", nothing)
    monkeypatch.setattr(Refund, "objects", nothing)
    monkeypatch.setattr(LedgerEntry, "objects", Money(rows))
    table = report._collectors(space, end)
    return table[(7, "INR")]["handed_over"] if table else Decimal("0")


@pytest.mark.parametrize("zone,day", DAYS)
def test_cash_handed_over_is_counted_up_to_the_last_day_inside_the_window(monkeypatch, zone, day):
    space = SimpleNamespace(pk=1, timezone=zone)
    low, high = local_day_bounds(space, day)
    rows = [(day - timedelta(days=1), Decimal("1")), (day, Decimal("10")), (day + timedelta(days=1), Decimal("100"))]
    # A window that ends at a local midnight does not reach into the day that starts there.
    assert handed_over(monkeypatch, space, low, rows) == 1
    assert handed_over(monkeypatch, space, high, rows) == 11
    # A rolling window that ends during a day counts that day, as it counts that day's receipts.
    assert handed_over(monkeypatch, space, low + US, rows) == 11
    assert handed_over(monkeypatch, space, high - US, rows) == 11
    assert handed_over(monkeypatch, space, None, rows) == 111


@pytest.mark.parametrize("zone,day", DAYS)
def test_a_downtime_with_no_length_at_midnight_belongs_to_the_day_it_starts(monkeypatch, zone, day):
    from apps.machines import access_scoping
    from apps.machines.models import Machine, MachineDowntime
    from apps.operations import schedule_comp1

    low, high = local_day_bounds(SimpleNamespace(timezone=zone), day)
    seen = {}

    class Downtimes:
        def filter(self, *conditions, **lookups):
            seen.update({"q": conditions[0]} if conditions else {"lookups": lookups})
            return self

        def select_related(self, *_names):
            return self

        def order_by(self, *_fields):
            return []

    monkeypatch.setattr(MachineDowntime, "objects", Downtimes())
    monkeypatch.setattr(Machine, "objects", SimpleNamespace(filter=lambda **kw: SimpleNamespace(values=lambda *f: [])))
    monkeypatch.setattr(access_scoping, "scope_machines_for_actor", lambda actor, query: query)
    schedule_comp1.downtime_rows(object(), SimpleNamespace(pk=1, timezone=zone), low, high)

    def listed(started_at, ended_at):
        row = {"started_at": started_at, "ended_at": ended_at}
        return started_at < seen["lookups"]["started_at__lt"] and matches(seen["q"], row)

    assert listed(low, low)
    assert listed(low - timedelta(hours=1), low + US)
    assert listed(low + US, None)
    assert not listed(low - US, low - US)
    assert not listed(low - timedelta(hours=1), low)
    assert not listed(high, high)
