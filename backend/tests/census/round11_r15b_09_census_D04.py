"""Round 15 lane B shard 09 (decisions 760, 898): payment-reminder step selection on the space's LOCAL days.

The reminder steps of a charge are the local midnights of ``day -1`` / ``due day`` / ``day +1`` (offsets from the due-day midnight, DST-aware: 23 h or 25 h on a change day). The ledger lookup
and the switch are stand-ins (``_eligible`` True, ``_payments`` a one-row set, ``_days`` fixed to (-1, 0, 1)); the real ``_steps`` / ``to_local`` / ``local_day_bounds`` and the function's own
comparisons decide. Independent oracle: local midnights built with ``zoneinfo``.

* ``payments.reminders._current_payment``     the LATEST elapsed step only (inclusive of its own instant); an advance / due-day step also only on its own local day
* ``payments.reminders.build_payment_message`` the same selection, mapped to ``payment_due_soon`` / ``payment_due_today`` / ``payment_overdue``
"""
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r15b_world_census_D04 import space_of
from tests.census.scenarios_census_D04 import EDGE, key

DAY = timedelta(days=1)


def _setup(case, patch):
    from apps.payments import reminders as module
    zone = ZoneInfo("America/New_York")

    def midnight(offset):
        return datetime.combine(case.date + offset * DAY, time(0), tzinfo=zone).astimezone(UTC)
    payment = NS(due_at=case.bounds[0] + timedelta(hours=12), pk=5, status="pending", makerspace_id=1,
                 subject_type="manual", subject_id=5)
    patch.setattr(module, "_eligible", lambda space: True)
    patch.setattr(module, "_payments", lambda space: NS(filter=lambda **given: NS(first=lambda: payment)))
    patch.setattr(module, "_days", lambda space: [-1, 0, 1])
    patch.setattr("apps.payments.checkout_coordination.settlement_in_progress", lambda row: False)  # c3779fe7a
    due = midnight(0)

    def reminder(step):
        offset = int((midnight(step) - due).total_seconds())
        return NS(subject="5", due_at=due, offset_seconds=offset, kind=f"day:{step}", remind_at=due + timedelta(seconds=offset)), payment
    return space_of(case), reminder, midnight, payment


def _probes(midnight):
    # (step, instant, selected): the latest elapsed step wins; steps -1 and 0 only live on their own local day
    return (
        (-1, midnight(-1) - EDGE, False), (-1, midnight(-1), True), (-1, midnight(0) - EDGE, True), (-1, midnight(0), False),
        (0, midnight(0) - EDGE, False), (0, midnight(0), True), (0, midnight(1) - EDGE, True), (0, midnight(1), False),
        (1, midnight(1) - EDGE, False), (1, midnight(1), True), (1, midnight(1) + EDGE, True), (1, midnight(2), True),
    )


def _current(operation):
    def exercise(invoke, case, patch):
        space, reminder, midnight, payment = _setup(case, patch)
        for step, now, selected in _probes(midnight):
            got = invoke(space, reminder(step)[0], now)
            assert (got is payment) is selected, (step, now)
            assert got is None or got is payment
    return callable_case(operation, exercise)


def _message(operation):
    def exercise(invoke, case, patch):
        space, reminder, midnight, payment = _setup(case, patch)
        events = {-1: "payment_due_soon", 0: "payment_due_today", 1: "payment_overdue"}
        for step, now, selected in _probes(midnight):
            got = invoke(space, reminder(step)[0], now, None)
            assert (got is not None) is selected, (step, now)
            if selected:
                assert got.event == events[step], (step, got.event)
    return callable_case(operation, exercise)


_R = "payments.reminders"
CASES = {
    key(_R, "_current_payment"): _current(key(_R, "_current_payment")),
    key(_R, "build_payment_message"): _message(key(_R, "build_payment_message")),
}
