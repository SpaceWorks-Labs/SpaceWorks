"""Half-open expiry, due-day projection, and elapsed-time scheduling oracles."""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import UUID

import pytest

from tests.census.scenarios_census_D04 import EDGE, key


def bounded(case, patch):
    from apps.makerspaces.private_upload_transport import bounded_not_after, PrivateTransportError
    now = case.now
    assert bounded_not_after(now=now, purpose_max_seconds=900) == now + timedelta(seconds=900)
    assert bounded_not_after(now=now, purpose_max_seconds=900,
                             limits=(None, now + timedelta(seconds=17, microseconds=999999))) == now + timedelta(seconds=17)
    for expiry in (now - EDGE, now, now + timedelta(microseconds=999999)):
        with pytest.raises(PrivateTransportError) as caught:
            bounded_not_after(now=now, purpose_max_seconds=900, limits=(expiry,))
        assert (caught.value.status, caught.value.code) == (410, "asset_expired")


def stage(case, patch, name):
    from apps.events.staged_forms import deadlines as module
    now, edge = case.now, case.bounds[1]
    if name == "resolve":
        result = module.resolve(triggered_at=now, event_start=now, event_end=edge,
                                opening_mode="trigger", due_mode="after_trigger", due_after_seconds=1800)
        assert (result.opens_at, result.due_at) == (now, edge)
        from apps.events.staged_forms.policy import StagePolicyError
        with pytest.raises(StagePolicyError) as caught:
            module.resolve(triggered_at=now, event_start=now, event_end=edge,
                           opening_mode="trigger", due_mode="absolute", due_at=now)
        assert caught.value.code == "stage_opening_not_before_due"
    else:
        assert module.reminder_times(triggered_at=now, due_at=edge, offsets=[-1801, -1800, -1799, -1]) == (
            now + timedelta(seconds=1), edge - timedelta(seconds=1))


def charge_due(case, patch):
    from apps.payments.due_dates import due_state
    start, end = case.bounds
    row = NS(status="pending", makerspace=case.space(), due_at=start - EDGE)
    expected = ((start - EDGE, "overdue"), (start, "due_today"), (end - EDGE, "due_today"), (end, "upcoming"))
    for at, state in expected:
        row.due_at = at
        assert due_state(row, now=case.now) == state
    row.status = "paid"
    assert due_state(row, now=case.now) == ""
    row.status, row.due_at = "pending", None
    assert due_state(row, now=case.now) == ""


def beat_due(case, patch):
    from apps.operations.models_scheduling import PeriodicTaskRun
    row = PeriodicTaskRun(last_run_at=case.bounds[0])
    deadline = row.last_run_at + timedelta(minutes=60)
    assert [row.is_due(at, 60) for at in (deadline - EDGE, deadline, deadline + EDGE)] == [False, True, True]


def charge_filter(case, patch):
    from apps.payments.due_dates import due_condition, filter_due

    class Rows:
        def filter(self, *args, **kwargs):
            return args, kwargs

    rows = Rows()
    assert filter_due(rows, case.space(), "", now=case.now) is rows
    start, end = case.bounds
    for state, children in (
        ("overdue", [("due_at__lt", start)]),
        ("due_today", [("due_at__gte", start), ("due_at__lt", end)]),
        ("upcoming", [("due_at__gte", end)]),
    ):
        condition = due_condition(case.space(), state, now=case.now)
        assert condition.children == children
        assert (condition.connector, condition.negated) == ("AND", False)
        assert filter_due(rows, case.space(), state, now=case.now) == ((condition,), {"status": "pending"})


def retention(case, patch):
    from apps.payments.event_payouts.retention_policy import Closure, deletion_due
    closure = Closure(terminal_financial_at=case.bounds[0], reason_code="settled",
                      operation_id=UUID(int=1), policy_revision=1, retention_days=1)
    deadline = case.bounds[0] + timedelta(hours=24)
    assert closure.expires_at == deadline
    for hold, liability in ((False, False), (True, False), (False, True), (True, True)):
        assert [deletion_due(now=at, closure=closure, hold_active=hold, liability_open=liability)
                for at in (deadline - EDGE, deadline, deadline + EDGE)] == (
                    [False, True, True] if not hold and not liability else [False, False, False])


def help_claim(case, patch, name):
    from apps.events.mentoring import help_expiry as module
    row = NS(state="claimed", claim_expires_at=case.now, expires_at=case.bounds[1])
    if name == "live_claim":
        assert [module.live_claim(row, at) for at in (case.now - EDGE, case.now, case.now + EDGE)] == [True, False, False]
    elif name == "deadline":
        assert module.deadline(row, NS(ends_at=case.now)) == case.now
        row.expires_at = None
        assert module.deadline(row, NS(ends_at=case.bounds[1])) == case.bounds[1]
    else:
        patch.setattr(module.timezone, "now", lambda: case.now)
        with pytest.raises(module.ProgrammeError) as caught:
            module.require_live(row, NS(ends_at=case.bounds[1]))
        assert (caught.value.status_code, caught.value.detail["code"]) == (409, "lease_lost")
        row.expires_at = case.now
        with pytest.raises(module.ProgrammeError) as caught:
            module.require_live(row, NS(ends_at=case.bounds[1]))
        assert (caught.value.status_code, caught.value.detail["code"]) == (409, "help_expired")


def bind(function, name):
    def run(case, patch):
        function(case, patch, name)
    return run


CASES = {
    key("makerspaces.private_upload_transport", "bounded_not_after"): bounded,
    **{key("events.staged_forms.deadlines", name): bind(stage, name) for name in ("resolve", "reminder_times")},
    key("payments.due_dates", "due_state"): charge_due,
    key("payments.due_dates", "filter_due"): charge_filter,
    key("payments.due_dates", "due_condition"): charge_filter,
    key("operations.models_scheduling", "PeriodicTaskRun.is_due"): beat_due,
    key("payments.event_payouts.retention_policy", "deletion_due"): retention,
    key("payments.event_payouts.retention_policy", "Closure.expires_at"): retention,
    **{key("events.mentoring.help_expiry", name): bind(help_claim, name) for name in (
        "deadline", "live_claim", "require_live")},
}
