"""Round 11 lane ``r5`` shard 02 (decision 760): more plain-object witnesses (serializer / admin / helper readers).

Same method as shard 01: the real function receives ``SimpleNamespace`` rows and a frozen clock, and the oracle is a
literal built from ``zoneinfo`` midnights or UTC instants.

* admin display columns that compare a stored instant with ``now`` (``IPAutoBlockAdmin.is_active``,
  ``StaffInvitationRecordAdmin.state``): live strictly before the instant, dead AT it;
* a serializer flag that compares a DATE with the space's local ``today`` (``get_overdue``);
* the availability query window: "ends in the future" is an instant, "at most 31 days" an ELAPSED duration;
* ``job_risk.reasons`` / ``for_serializer``: a needed-by DATE against the space's local day, an ETA instant against a date;
* the platform quota month in ``admin_limits._counted`` (UTC month, deliberate platform unit);
* ``volunteer_hours._check``: "no future day" uses the SPACE's local day.
"""
from importlib import import_module
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import freeze_module, utc_month_start
from tests.census.round11_op_world_census_D04 import HOUR, ONE_DAY, freeze_clock, local_midnight
from tests.census.round11_r5_01_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def availability_window(case, invoke, patch):
    """``validate``: the window must END after now (an instant) and span at most 31 ELAPSED days (744 h)."""
    from rest_framework.exceptions import ValidationError

    from apps.bookings.serializers_public import PublicSpaceAvailabilityQuerySerializer as Query

    start, end = case.bounds

    def run(starts, ends):
        serializer = Query(data={"starts_at": starts.isoformat(), "ends_at": ends.isoformat()})
        return invoke(serializer, {"starts_at": starts, "ends_at": ends})

    freeze(patch, end - EDGE)
    assert run(start, end)["ends_at"] == end
    freeze(patch, end)
    refused = False
    try:
        run(start, end)
    except ValidationError as error:
        refused = "ends_at" in error.detail
    assert refused, "a window ending exactly now was accepted"
    freeze(patch, start - HOUR)
    assert run(start, start + 744 * HOUR)["ends_at"] == start + 744 * HOUR  # 31 x 24 h, whatever the DST shifts
    try:
        run(start, start + 744 * HOUR + EDGE)
    except ValidationError as error:
        assert "ends_at" in error.detail
    else:
        raise AssertionError("a window longer than 31 days was accepted")


def schedule_overdue(case, invoke, patch):
    """``get_overdue``: a calendar maintenance schedule is overdue from its ``next_due`` local day on (f45b43960: one rule with the lockout)."""
    row = NS(is_active=True, trigger="days", next_due=case.date)
    for today, overdue in ((case.date - ONE_DAY, False), (case.date, True), (case.date + ONE_DAY, True)):
        assert invoke(NS(context={"today": today}), row) is overdue, today
    assert invoke(NS(context={"today": case.date + ONE_DAY}), NS(**{**vars(row), "is_active": False})) is False


def counted_month(case, invoke, patch):
    """``_counted``: a stocktake session counts toward the UTC quota month from its first instant (a platform unit)."""
    quota = import_module("apps.managed_hosting.extra_quota_counters")
    month = utc_month_start(case.now)
    freeze_module(patch, quota, case.now)
    name = "stocktake_sessions_monthly"
    assert invoke(NS(started_at=month), name) is True
    assert invoke(NS(started_at=month - EDGE), name) is False
    assert invoke(NS(started_at=None), name) is True
    assert invoke(None, name) is False
    assert invoke(NS(is_archived=False), "products") is True and invoke(NS(is_archived=True), "products") is False


def risk_reasons(case, invoke, patch):
    """``reasons``: a needed-by DATE is compared with the space's local ``today``; an ETA INSTANT is read as a local date."""
    from apps.machines.job_risk import LATE, PASSED, SOON

    end, space, today = case.bounds[1], case.space(), case.date

    def row(status="pending", needed=today):
        return NS(status=status, needed_by=needed)

    assert invoke(row(needed=today - ONE_DAY), None, today, space) == [PASSED]
    assert invoke(row(), None, today, space) == [SOON]
    assert invoke(row(needed=today + ONE_DAY), None, today, space) == [SOON]
    assert invoke(row(needed=today + 2 * ONE_DAY), None, today, space) == []
    assert invoke(row("in_progress"), None, today, space) == []
    assert invoke(row(needed=None), None, today, space) == [] and invoke(row("closed"), None, today, space) == []
    assert invoke(row("in_progress"), {"estimated_finish_at": end.isoformat()}, today, space) == [LATE]  # local day + 1
    assert invoke(row("in_progress"), {"estimated_finish_at": (end - EDGE).isoformat()}, today, space) == []


def risk_for_serializer(case, invoke, patch):
    """``for_serializer``: the space's local TODAY (not UTC's) decides passed/soon, per response."""
    from apps.machines.job_risk import PASSED, SOON

    start, end = case.bounds
    space = case.space()
    for needed, outcomes in ((case.date, ((start - EDGE, [SOON]), (end - EDGE, [SOON]), (end, [PASSED]))),
                             (case.date + 2 * ONE_DAY, ((end - EDGE, []), (end, [SOON])))):
        for at, want in outcomes:
            freeze_clock(patch, at)
            row = NS(status="pending", needed_by=needed, makerspace_id=1, makerspace=space)
            assert invoke(NS(context={}), row, None) == want, (needed, at)


def volunteer_day(case, invoke, patch):
    """``_check``: hours may be logged up to the space's LOCAL today, never for a later day."""
    from rest_framework.exceptions import ValidationError

    start, end = case.bounds
    space = case.space()
    for at, today in ((start - EDGE, case.date - ONE_DAY), (start, case.date), (end - EDGE, case.date),
                      (end, case.date + ONE_DAY)):
        freeze(patch, at)
        invoke(60, today, space)
        try:
            invoke(60, today + ONE_DAY, space)
        except ValidationError as error:
            assert "worked_on" in error.detail, at
        else:
            raise AssertionError(("future day accepted", at))


def renewal_steps(case, invoke, patch):
    """``_steps``: reminder days are LOCAL midnights around the expiry's local date; grace / lapse are exact instants."""
    end = case.bounds[1]
    plan = NS(reminder_days_before=[7, 1], reminder_days_after=[3])
    space = case.space()
    for ends_at, expiry in ((end - EDGE, case.date), (end, case.date + ONE_DAY)):
        grace = ends_at + 2 * ONE_DAY
        steps = invoke(space, NS(ends_at=ends_at, plan=plan, grace_until=grace))
        assert steps == [(f"day:{day}", local_midnight(expiry + day * ONE_DAY)) for day in (-7, -1, 0, 3)] + [
            ("grace_started", ends_at), ("lapsed", grace)], ends_at
    steps = invoke(space, NS(ends_at=end, plan=plan, grace_until=end))  # no grace: only the lapse instant is added
    assert steps[-1] == ("lapsed", end) and ("grace_started", end) not in steps


def display_online(case, invoke, patch):
    """``_row``: a display screen is ``online`` while its last heartbeat is within ``ONLINE_WITHIN`` ELAPSED time (inclusive)."""
    from datetime import timedelta
    from apps.presence.views_display_admin import ONLINE_WITHIN
    assert ONLINE_WITHIN == timedelta(seconds=60)  # the length itself: a changed number fails
    from apps.presence.views_display_admin import ONLINE_WITHIN

    now = case.now
    base = dict(pk=1, name="Census", panels=[], rotation_seconds=10, announcement="", layout="grid", theme="light",
                privacy="full", refresh_seconds=60, slide_seconds=None, players=NS(all=lambda: []), link_secret_enc="",
                claimed_at=None)
    for seen, online in ((now - ONLINE_WITHIN, True), (now - ONLINE_WITHIN - EDGE, False), (now, True), (None, False)):
        assert invoke(NS(last_seen_at=seen, **base), now)["online"] is online, seen


_WITNESSES = (
    ("bookings.serializers_public", "PublicSpaceAvailabilityQuerySerializer.validate", availability_window),
    ("maintenance.serializers", "MaintenanceScheduleSerializer.get_overdue", schedule_overdue),
    ("makerspaces.admin_limits", "_counted", counted_month),
    ("makerspaces.membership_renewal_reminders", "_steps", renewal_steps),
    ("presence.views_display_admin", "_row", display_online),
    ("machines.job_risk", "reasons", risk_reasons),
    ("machines.job_risk", "for_serializer", risk_for_serializer),
    ("makerspaces.volunteer_hours", "_check", volunteer_day),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
