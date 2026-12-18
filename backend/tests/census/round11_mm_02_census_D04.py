"""Round 11 lane ``mm`` shard 02 (decision 760): supervised sessions and machine-session lifecycle at an instant.

Shape: a workflow function stamps ``timezone.now()`` into a row, or decides by comparing a stored instant with
``now``. Each witness builds a fresh persisted machines world per boundary instant (``end - 1us``, ``end``,
``end + 1us``; ``end`` = next local midnight in New York), freezes the clock there, runs the REAL function and
compares the stored row with that instant, including the ``max(now, started)`` clamps. Another tenant's rows
never change an answer.
"""
from datetime import timedelta
from types import SimpleNamespace

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mm_world_census_D04 import (
    clock, edges3, live_session, machines_world, new_machine, new_member, presence, supervised)
from tests.census.scenarios_census_D04 import EDGE, key

HOUR = timedelta(hours=1)


def participant(session, user, added_at, **values):
    from apps.machines.models import SupervisedParticipant

    return SupervisedParticipant.objects.create(session=session, user=user, added_by=session.instructor,
                                                added_at=added_at, **values)


def use_row(session, user, started_at, ended_at=None):
    from apps.machines.models import SupervisedUse

    return SupervisedUse.objects.create(session=session, user=user, instructor=session.instructor,
                                        started_at=started_at, ended_at=ended_at)


def may_use_supervised(case, invoke, patch):
    """``may_use_supervised``: opened/added inclusive, removed/closed exclusive (``<= at`` / ``> at``)."""
    from apps.machines.models import SupervisedParticipant, SupervisedSession

    w = machines_world(case, "may")
    session = supervised(w, w.start)
    row = participant(session, w.member, w.start)
    later, _ = new_member(w.space, "late")
    participant(session, later, w.start + HOUR)
    for at, allowed in ((w.start - EDGE, False), (w.start, True), (w.end - EDGE, True), (w.end, True)):
        assert invoke(w.member, w.machine, at) is allowed, at
    assert invoke(later, w.machine, w.start) is False and invoke(later, w.machine, w.start + HOUR) is True
    SupervisedSession.objects.filter(pk=session.pk).update(closed_at=w.end)
    for at, allowed in ((w.end - EDGE, True), (w.end, False), (w.end + EDGE, False)):
        assert invoke(w.member, w.machine, at) is allowed, at
    SupervisedSession.objects.filter(pk=session.pk).update(closed_at=None)
    SupervisedParticipant.objects.filter(pk=row.pk).update(removed_at=w.end)
    for at, allowed in ((w.end - EDGE, True), (w.end, False)):
        assert invoke(w.member, w.machine, at) is allowed, at
    assert invoke(w.stranger.actor, w.machine, w.start) is False and invoke(None, w.machine, w.start) is False
    clock(patch, w.end - EDGE)
    assert invoke(w.member, w.machine) is True  # the default clock path


def open_session(case, invoke, patch):
    """``open_session``: ``opened_at`` is the clock at the call, and a second open on the machine is refused."""
    from apps.machines.sessions_rules import SessionRefused

    for at in edges3(case):
        w = machines_world(case, "open")
        clock(patch, at)
        row = invoke(w.machine, w.staff)
        assert (row.opened_at, row.closed_at, row.instructor_id) == (at, None, w.staff.pk), at
        try:
            invoke(w.machine, w.staff)
        except SessionRefused as refused:
            assert refused.code == "machine_in_use", at
        else:
            raise AssertionError(("a second open session was allowed", at))


def add_supervisee(case, invoke, patch):
    """``add_supervisee``: ``added_at`` is the clock; re-adding a removed person restamps it and clears ``removed_at``."""
    for at in edges3(case):
        w = machines_world(case, "add")
        session = supervised(w, at - HOUR)
        clock(patch, at)
        row = invoke(session, w.member, actor=w.staff)
        assert (row.added_at, row.removed_at) == (at, None), at
        assert invoke(session, w.member, actor=w.staff).pk == row.pk  # idempotent while present
        type(row).objects.filter(pk=row.pk).update(removed_at=at)
        clock(patch, at + HOUR)
        again = invoke(session, w.member, actor=w.staff)
        assert (again.pk, again.added_at, again.removed_at) == (row.pk, at + HOUR, None), at


def remove_supervisee(case, invoke, patch):
    """``remove_supervisee``: ``removed_at`` and the person's open use end at the same clock instant."""
    from apps.machines.models import SupervisedUse

    for at in edges3(case):
        w = machines_world(case, "rem")
        session = supervised(w, at - 2 * HOUR)
        participant(session, w.member, at - HOUR)
        use = use_row(session, w.member, at - HOUR)
        clock(patch, at)
        row = invoke(session, w.member, actor=w.staff)
        assert row.removed_at == at, at
        assert SupervisedUse.objects.get(pk=use.pk).ended_at == at, at


def start_use(case, invoke, patch):
    """``start_use``: ``started_at`` is the clock; a person who is not in the session is refused."""
    from apps.machines.sessions_rules import SessionRefused

    for at in edges3(case):
        w = machines_world(case, "use")
        session = supervised(w, at - 2 * HOUR)
        clock(patch, at)
        outsider, _ = new_member(w.space, "outsider")
        try:
            invoke(session, outsider, actor=w.staff)
        except SessionRefused as refused:
            assert refused.code == "not_supervised", at
        else:
            raise AssertionError(("an unsupervised person started a use", at))
        participant(session, w.member, at - HOUR)
        use = invoke(session, w.member, actor=w.staff)
        assert (use.started_at, use.ended_at) == (at, None), at


def end_use(case, invoke, patch):
    """``end_use``: ``ended_at = max(now, started_at)``; a clock behind the start can never end a use before it."""
    for at in edges3(case):
        w = machines_world(case, "enduse")
        session = supervised(w, at - 2 * HOUR)
        behind = use_row(session, w.member, at)
        clock(patch, at - HOUR)
        assert invoke(behind, actor=w.staff).ended_at == at, at  # clamped to the start
        ahead = use_row(session, w.member, at - HOUR)
        clock(patch, at + HOUR)
        assert invoke(ahead, actor=w.staff).ended_at == at + HOUR, at


def close_session(case, invoke, patch):
    """``close_session``: ``closed_at = max(now, opened_at)`` and every open use ends at ``now``."""
    from apps.machines.models import SupervisedUse

    for at in edges3(case):
        w = machines_world(case, "close")
        session = supervised(w, at - HOUR)
        use = use_row(session, w.member, at - HOUR)
        clock(patch, at)
        assert invoke(session, actor=w.staff).closed_at == at, at
        assert SupervisedUse.objects.get(pk=use.pk).ended_at == at, at
        other = machines_world(case, "closeb")
        late = supervised(other, at)
        clock(patch, at - HOUR)
        assert invoke(late, actor=other.staff).closed_at == at, at  # a clock behind the open instant clamps


def supervisee_pool(case, invoke, patch):
    """``supervisee_pool``: people checked in NOW (``expires_at > now``, not ended) in THIS space only."""
    from apps.accounts.models import User

    w = machines_world(case, "pool")
    session = supervised(w, w.start)
    here = presence(w, w.start, w.end)
    presence(SimpleNamespace(space=w.stranger.space, member=w.stranger.actor), w.start, w.end)
    for at, ids in ((w.end - EDGE, {w.member.pk}), (w.end, set()), (w.end + EDGE, set())):
        clock(patch, at)
        assert set(User.objects.filter(invoke(session)).values_list("pk", flat=True)) == ids, at
    type(here).objects.filter(pk=here.pk).update(ended_at=w.start)
    clock(patch, w.end - EDGE)
    assert not User.objects.filter(invoke(session)).exists()  # a checked-out person is not in the pool


def due_stop(case, invoke, patch):
    """``due_stop``: earliest of max length / check-out / closing; due only once that instant is reached."""
    from apps.makerspaces.models import Makerspace

    w = machines_world(case, "due")
    session = live_session(w, w.start)
    minutes = timedelta(minutes=240)
    assert invoke(session, w.start + minutes - EDGE) is None
    assert invoke(session, w.start + minutes) == ("max_length", w.start + minutes)
    presence(w, w.start - HOUR, w.end, ended_at=w.start + timedelta(minutes=30))
    assert invoke(session, w.start + timedelta(minutes=30) - EDGE) is None
    assert invoke(session, w.start + timedelta(minutes=30)) == ("check_out", w.start + timedelta(minutes=30))
    Makerspace.objects.filter(pk=w.space.pk).update(opening_hours={"exceptions": {case.day: [
        {"start": "00:00", "end": "24:00"}]}})
    other_member, _ = new_member(w.space, "closer")
    late = live_session(w, w.end - HOUR, machine=new_machine(w.space, "due2")[1], member=other_member)
    late.makerspace.refresh_from_db()
    assert invoke(late, w.end - EDGE) is None
    assert invoke(late, w.end) == ("closing", w.end)  # the local midnight, not the UTC one


def check_out(case, invoke, patch):
    """``_check_out``: the member's latest presence ended (or lapsed at ``expires_at <= now``) is their check-out."""
    w = machines_world(case, "chk")
    session = live_session(w, w.start)
    assert invoke(session, w.end) is None  # no presence at all
    row = presence(w, w.start - HOUR, w.end)
    assert invoke(session, w.end - EDGE) is None  # still checked in
    assert invoke(session, w.end) == w.end  # lapsed exactly at its expiry
    assert invoke(session, w.start - HOUR - EDGE) is None  # the presence had not started yet
    type(row).objects.filter(pk=row.pk).update(ended_at=w.start + HOUR)
    assert invoke(session, w.end - EDGE) == w.start + HOUR
    foreign = live_session(machines_world(case, "chk2"), w.start)
    assert invoke(foreign, w.end) is None  # another tenant's member never inherits this presence


def run_session_sweep(case, invoke, patch):
    """``run_session_sweep``: a live session auto-stops AT its max-length instant (flagged), not one microsecond before."""
    w = machines_world(case, "sweep")
    session = live_session(w, w.start)
    due = w.start + timedelta(minutes=240)
    assert invoke(now=due - EDGE)["auto_stopped"] == 0
    session.refresh_from_db()
    assert session.ended_at is None
    assert invoke(now=due)["auto_stopped"] == 1
    session.refresh_from_db()
    assert (session.ended_at, session.stop_reason, session.flagged) == (due, "max_length", True)
    assert session.duration_minutes == 240
    assert invoke(now=due + HOUR)["auto_stopped"] == 0  # a stopped session is never stopped twice


def stop_session(case, invoke, patch):
    """``stop``: ``ended_at = max(at or now, started_at)`` and minutes are the true elapsed time of the local day."""
    from apps.machines.sessions_rules import SessionRefused

    day_minutes = {"spring": 1380, "fall": 1500}.get(case.name, 1440)
    w = machines_world(case, "stop")
    done = invoke(live_session(w, w.start), actor=w.staff, reason="staff", at=w.end)
    assert (done.ended_at, done.duration_minutes, done.flagged) == (w.end, day_minutes, False)
    try:
        invoke(done, actor=w.staff, reason="staff")
    except SessionRefused as refused:
        assert refused.code == "session_closed"
    else:
        raise AssertionError("a closed session was stopped twice")
    second, member = new_machine(w.space, "stop2")[1], new_member(w.space, "stopper")[0]
    clamped = invoke(live_session(w, w.end, machine=second, member=member), actor=w.staff, reason="staff", at=w.start)
    assert (clamped.ended_at, clamped.duration_minutes) == (w.end, 0)
    third, member3 = new_machine(w.space, "stop3")[1], new_member(w.space, "stopper3")[0]
    clock(patch, w.end - EDGE)
    default = invoke(live_session(w, w.start, machine=third, member=member3), actor=w.staff, reason="staff")
    assert (default.ended_at, default.duration_minutes) == (w.end - EDGE, day_minutes)


def start_session(case, invoke, patch):
    """``start``: ``started_at`` is the supplied ``now`` (or the clock); the machine admits one live session."""
    from apps.machines import sessions_service
    from apps.machines.sessions_rules import SessionRefused

    patch.setattr(sessions_service, "require_can_start", lambda *args, **values: None)  # gates have their own rows
    for at in edges3(case):
        w = machines_world(case, "start")
        row = invoke(w.machine, w.member, actor=w.staff, source="staff", now=at)
        assert (row.started_at, row.ended_at, row.member_id) == (at, None, w.member.pk), at
        try:
            invoke(w.machine, new_member(w.space, "second")[0], actor=w.staff, source="staff", now=at)
        except SessionRefused as refused:
            assert refused.code == "machine_in_use", at
        else:
            raise AssertionError(("two live sessions on one machine", at))
        clock(patch, at)
        free = new_machine(w.space, "start2")[1]
        assert invoke(free, w.member, actor=w.staff, source="staff").started_at == at, at


_WITNESSES = (
    ("machines.supervised", "may_use_supervised", may_use_supervised),
    ("machines.supervised", "open_session", open_session),
    ("machines.supervised", "add_supervisee", add_supervisee),
    ("machines.supervised", "remove_supervisee", remove_supervisee),
    ("machines.supervised", "start_use", start_use),
    ("machines.supervised", "end_use", end_use),
    ("machines.supervised", "close_session", close_session),
    ("machines.views_supervised", "supervisee_pool", supervisee_pool),
    ("machines.sessions_sweep", "due_stop", due_stop),
    ("machines.sessions_sweep", "_check_out", check_out),
    ("machines.sessions_sweep", "run_session_sweep", run_session_sweep),
    ("machines.sessions_service", "stop", stop_session),
    ("machines.sessions_service", "start", start_session),
)
CASES = {key(module, name): callable_case(key(module, name), lambda invoke, scenario, patch, w=witness:
                                          w(scenario, invoke, patch))
         for module, name, witness in _WITNESSES}
DATABASE_CASES = set(CASES)
