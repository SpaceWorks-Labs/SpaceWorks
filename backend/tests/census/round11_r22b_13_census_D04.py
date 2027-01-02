"""Round 22B shard 13 (decisions 627, 760): operations listings and platform signals.

* ``platform_signals.scheduler_snapshot``  a periodic task is ``warn`` once its last run is STRICTLY older than three cadences (stand-in run rows)
* ``requests_hub.registry.hub_row``        ``overdue`` is ``due_at < now`` (strict); a date-granular source is never judged here
* ``schedule_loans.loan_rows``             an open loan lists while ``return_due_at`` is in ``[low, high)`` (persisted, ``window_case``)
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, window_case
from tests.census.round11_r8_world_census_D04 import loan
from tests.census.scenarios_census_D04 import EDGE, key


def scheduler_snapshot(invoke, case, patch):
    from apps.operations import platform_signals as module
    end = case.bounds[1]
    cadence = 60
    last = end - timedelta(minutes=3 * cadence)
    patch.setattr(module, "SCHEDULED_TASKS", (("census", "apps.census.task", cadence),))
    runs = [NS(name="census", last_run_at=last, last_error="")]
    patch.setattr(module, "PeriodicTaskRun", NS(objects=NS(all=lambda: runs)))
    for now, want in ((end - EDGE, "ok"), (end, "ok"), (end + EDGE, "warn")):
        assert invoke(now)[0]["status"] == want, (case.name, now)
    runs[0] = NS(name="census", last_run_at=last, last_error="boom")
    assert invoke(end + EDGE)[0]["status"] == "error"
    runs.clear()
    assert invoke(end)[0]["status"] == "warn", "a task that never ran is a warning"


def hub_row(invoke, case, patch):
    from apps.operations.requests_hub import registry as module
    patch.setattr(module, "person", lambda value: None)
    end = case.bounds[1]
    dated = NS(key="census", area="events", due_is_date=False, quick=(), quick_statuses=())
    for now, overdue in ((end - EDGE, False), (end, False), (end + EDGE, True)):
        row = invoke(dated, NS(pk=1), title="t", status="open", created_at=end, tab="x", filters={}, due_at=end, now=now)
        assert row["overdue"] is overdue, (case.name, now)
        assert invoke(NS(**{**dated.__dict__, "due_is_date": True}), NS(pk=1), title="t", status="open", created_at=end, tab="x",
                      filters={}, due_at=end, now=now)["overdue"] is False, "a day-granular deadline is judged by the listing"
    assert invoke(dated, NS(pk=1), title="t", status="open", created_at=end, tab="x", filters={}, due_at=None, now=end)["overdue"] is False


def _issued_loan(tenant, at, i):
    return loan(tenant, at)


def loans_call(invoke, tenant, window):
    return invoke(tenant.actor, tenant.space, window[0], window[1], window[1])


_HUB = key("operations.requests_hub.registry", "hub_row")
_SNAP = key("operations.platform_signals", "scheduler_snapshot")
_LOANS = key("operations.schedule_loans", "loan_rows")
CASES = {
    _SNAP: callable_case(_SNAP, scheduler_snapshot),
    _HUB: callable_case(_HUB, hub_row),
    _LOANS: window_case(_LOANS, loans_call, ((_issued_loan, HALF_OPEN),)),
}
DATABASE_CASES = {_LOANS}
