"""Round 21 shard 01 (decisions 627, 760): volunteer shift commands on ``round11_r21_world.shift_world`` (a New York space).

* ``shift_workflow.apply.mutate``   a signup is refused with ``shift_closed`` when ``now >= signup_deadline`` (the deadline instant is already late)
* ``shift_workflow._approve_locked`` the automatic approval stamps ``approved_at`` with the exact clock (no skew across a DST change)
* ``shift_workflow.conflicts``      two approved shifts conflict only on a HALF-OPEN overlap (``a.start < b.end`` and ``a.end > b.start``)
* ``shift_workflow.promote_locked`` a withdrawal promotes the waitlist only while ``now < shift.starts_at``
* ``shift_workflow.transition.mutate`` a staff approval is refused with ``shift_closed`` when ``now >= shift.starts_at``
* ``notifications.schedule_signup_locked`` the week / two-days / day-of notices exist only when their instant is ``>= now`` (inclusive)
"""
from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r21_world_census_D04 import (
    DAY, HOUR, add_shift, apply_payload, freeze, new_volunteer, probes, shift_world, signup, staff_payload)
from tests.census.scenarios_census_D04 import EDGE, key

_C = "events.contributions."


def _closed(error):
    return error.detail["code"] == "shift_closed"


def apply_mutate(scenario, patch):
    from apps.events.contributions import shift_workflow
    from apps.events.contributions.errors import ProgrammeError
    w = shift_world(scenario, patch)
    shift = add_shift(w, w.end + HOUR, deadline=w.end)
    for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
        user, role = new_volunteer(w)
        freeze(patch, at)
        try:
            row = shift_workflow.apply(actor=user, event_id=w.event.pk, shift_id=shift.pk, payload=apply_payload(shift, role)).row
            refused = False
        except ProgrammeError as error:
            assert _closed(error), (scenario.name, at, error.detail)
            refused = True
        assert refused is closed, (scenario.name, at)
        if not refused:
            assert row.state == "approved", (scenario.name, at, row.state)


def approve_stamp(scenario, patch):
    from apps.events.contributions import shift_workflow
    w = shift_world(scenario, patch)
    shift = add_shift(w, w.end + 3 * DAY)
    for at in probes(scenario)[1]:
        user, role = new_volunteer(w)
        freeze(patch, at)
        row = shift_workflow.apply(actor=user, event_id=w.event.pk, shift_id=shift.pk, payload=apply_payload(shift, role)).row
        row.refresh_from_db()
        assert (row.state, row.approved_at, row.approved_by_id) == ("approved", at, user.pk), (scenario.name, at, row.state, row.approved_at)


def conflicts(invoke, scenario, patch):
    w = shift_world(scenario, patch)
    user, role = new_volunteer(w)
    held = add_shift(w, w.end, length=2 * HOUR)  # [end, end + 2h)
    signup(w, held, user, role, "approved")
    pending_user, pending_role = new_volunteer(w)
    signup(w, held, pending_user, pending_role, "applied")
    cases = ((held.starts_at - 2 * HOUR, 2 * HOUR, False), (held.starts_at - 2 * HOUR, 2 * HOUR + EDGE, True),
             (held.ends_at, HOUR, False), (held.ends_at - EDGE, HOUR, True), (held.starts_at, 2 * HOUR, True))
    for starts, length, expected in cases:
        other = add_shift(w, starts, length=length)
        assert invoke(member_id=user.pk, shift=other) is expected, (scenario.name, starts, length)
        assert invoke(member_id=pending_user.pk, shift=other) is False, (scenario.name, "only approved signups conflict")
    assert invoke(member_id=user.pk, shift=held, exclude_signup=held.signups.get(member=user).pk) is False


def promote(scenario, patch):
    from apps.events.contributions import shift_workflow
    w = shift_world(scenario, patch)
    for at, promoted in zip(probes(scenario)[1], (True, False, False), strict=True):
        shift = add_shift(w, w.end, capacity=1)
        holder, holder_role = new_volunteer(w)
        waiting, waiting_role = new_volunteer(w)
        held = signup(w, shift, holder, holder_role, "approved")
        queued = signup(w, shift, waiting, waiting_role, "waitlisted")
        freeze(patch, at)
        shift_workflow.transition(actor=holder, event_id=w.event.pk, signup_id=held.pk, payload=staff_payload(held), action="withdraw")
        queued.refresh_from_db()
        assert queued.state == ("approved" if promoted else "waitlisted"), (scenario.name, at, queued.state)


def transition_approve(scenario, patch):
    from apps.events.contributions import shift_workflow
    from apps.events.contributions.errors import ProgrammeError
    w = shift_world(scenario, patch)
    for at, closed in zip(probes(scenario)[1], (False, True, True), strict=True):
        shift = add_shift(w, w.end, approval_required=True)
        user, role = new_volunteer(w)
        queued = signup(w, shift, user, role, "applied")
        freeze(patch, at)
        try:
            shift_workflow.transition(actor=w.issuer, event_id=w.event.pk, signup_id=queued.pk, payload=staff_payload(queued),
                                      action="approve", staff=True)
            refused = False
        except ProgrammeError as error:
            assert _closed(error), (scenario.name, at, error.detail)
            refused = True
        assert refused is closed, (scenario.name, at)
        queued.refresh_from_db()
        assert queued.state == ("applied" if closed else "approved"), (scenario.name, at, queued.state)


def schedule_notices(invoke, scenario, patch):
    from apps.events.contributions.models_notices import EventContributorNotice
    w = shift_world(scenario, patch)
    # day_of = the space-local midnight of the shift's start date (= ``end`` for a start at 12:00 local that day);
    # week / two_days = start minus 7 / 2 elapsed days.
    for kind, starts in (("day_of", w.end + 12 * HOUR), ("week", w.end + 7 * DAY), ("two_days", w.end + 2 * DAY)):
        for at, present in zip(probes(scenario)[1], (True, True, False), strict=True):
            user, role = new_volunteer(w)
            shift = add_shift(w, starts)
            row = signup(w, shift, user, role, "approved")
            freeze(patch, at)
            invoke(row)
            notice = EventContributorNotice.objects.filter(signup=row, kind=kind).first()
            assert (notice is not None) is present, (scenario.name, kind, at)
            if notice:
                assert notice.available_at == (w.end if kind != "day_of" else w.end), (scenario.name, kind, notice.available_at)


CASES = {
    key(_C + "shift_workflow", "apply.mutate"): apply_mutate,
    key(_C + "shift_workflow", "_approve_locked"): approve_stamp,
    key(_C + "shift_workflow", "conflicts"): callable_case(key(_C + "shift_workflow", "conflicts"), conflicts),
    key(_C + "shift_workflow", "promote_locked"): promote,
    key(_C + "shift_workflow", "transition.mutate"): transition_approve,
    key(_C + "notifications", "schedule_signup_locked"): callable_case(key(_C + "notifications", "schedule_signup_locked"), schedule_notices),
}
DATABASE_CASES = set(CASES)
