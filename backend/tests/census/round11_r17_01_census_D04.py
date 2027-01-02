"""Round 17 shard 01 (decisions 760, 898): the mentoring help queue on the programme world (``round11_r17_world``), every clock probed at ``end-1us``, ``end``, ``end+1us``.

* ``help_expiry.expire``  an open row dies when ``deadline <= now`` (``expires_at`` and the event end, INCLUSIVE); a claim lease is released when ``claim_expires_at <= now``
* ``help_expiry.release_locked``  the lease release re-opens the row, stamps ``last_opened_at = now`` and bumps ``open_generation``
* ``projections.help_request``  a request past its deadline (``<= now``) offers no actions
* ``help_workflow.create.mutate``  ``expires_at = min(event end, now + expiry minutes)`` and ``exclusive_until = now + 5 min``
* ``help_workflow.command.mutate``  a mentor's other claim blocks a new claim only while ``claim_expires_at > now`` (STRICT); a lapsed one is released as ``lease_expired``
* ``notifications.escalate``  an open request is escalated after ``last_opened_at <= now - 15 min`` while ``event end > now`` and not ``expires_at <= now``
* ``notifications.deliver_one`` / ``.provider``  an intent is delivered once ``available_at <= now`` (a free claim); the alert is stale when ``deadline <= now``
* ``policy.mentor_for``  on shift while ``start <= now < end``; ``policy.visit_eligible``  a team assignment counts from ``active_from <= now``, the priority window holds while ``now < priority_until``
"""
from datetime import timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r17_world_census_D04 import (DAY, claimed_request, help_request, help_world, probes, retire,
                                                       set_event_window)
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import key

_M = "events.mentoring."


def _each(patch, case, expected, build, call, check=None, cleanup=retire):
    """One fresh row per probe clock; ``call(row, at)`` runs the real function, ``check(got, want, row, at)`` asserts."""
    _, clocks = probes(case)
    for at, want in zip(clocks, expected, strict=True):
        row = build(at)
        freeze(patch, at)
        got = call(row, at)
        check(got, want, row, at)
        cleanup(row.pk)


def expire(invoke, case, patch):
    w = help_world(case, patch)
    end = w.end
    count = lambda row, at: invoke(event_id=w.event.pk)
    def same(got, want, row, at):
        assert got == want, (case.name, at, got, want)
    _each(patch, case, (0, 1, 1), lambda at: help_request(w, expires_at=end), count, same)
    _each(patch, case, (0, 1, 1), lambda at: claimed_request(w, end), count, same)
    set_event_window(w, starts_at=end - DAY, ends_at=end)
    _each(patch, case, (0, 1, 1), lambda at: help_request(w, expires_at=None), count, same)


def release_locked(invoke, case, patch):
    from apps.events.mentoring import help_expiry
    from apps.events.mentoring.models import EventHelpRequest
    w = help_world(case, patch)
    spy = []
    patch.setattr(help_expiry, "release_locked", lambda **values: (spy.append(values["kind"]), invoke(**values))[1])

    def check(got, want, row, at):
        assert spy == want, (case.name, at, spy)
        if want:
            fresh = EventHelpRequest.objects.get(pk=row.pk)
            assert fresh.state == "open" and fresh.last_opened_at == at and fresh.open_generation == 2, (case.name, at)
        spy.clear()
    _each(patch, case, ([], ["lease_expired"], ["lease_expired"]), lambda at: claimed_request(w, w.end),
          lambda row, at: help_expiry.expire(event_id=w.event.pk), check)


def projection(invoke, case, patch):
    w = help_world(case, patch)

    def check(got, want, row, at):
        assert (got["allowed_actions"] == []) is want, (case.name, at, got["allowed_actions"])
    _each(patch, case, (False, True, True), lambda at: help_request(w, expires_at=w.end),
          lambda row, at: invoke(row, actor=w.users[0], event=w.event, member=True), check)


def create_mutate(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import help_workflow
    from apps.events.mentoring.models import EventHelpRequest
    from tests.events.programme.mentoring.helpers import help_payload
    w = help_world(case, patch)
    minutes = timedelta(minutes=w.type.expiry_minutes)
    for ends in (w.end, w.end + 365 * DAY):  # the event end caps the window; a far end leaves now + expiry minutes
        set_event_window(w, starts_at=w.end - DAY, ends_at=ends)
        _, clocks = probes(case)
        for at in clocks:
            freeze(patch, at)
            if at >= ends:
                before = EventHelpRequest.objects.filter(event=w.event).count()
                with pytest.raises(ProgrammeError) as refused:
                    help_workflow.create(actor=w.users[0], event_id=w.event.pk, payload=help_payload(w.team.pk))
                assert (refused.value.status_code, refused.value.detail["code"]) == (409, "event_help_unavailable")
                assert EventHelpRequest.objects.filter(event=w.event).count() == before
                continue
            row = help_workflow.create(actor=w.users[0], event_id=w.event.pk, payload=help_payload(w.team.pk)).row
            assert row.expires_at == min(ends, at + minutes), (case.name, ends, at)
            assert row.exclusive_until == at + timedelta(minutes=5), (case.name, at)
            retire(row.pk)


def notice_locked(invoke, case, patch):
    """The created-notice intent becomes deliverable at the instant it was raised (``available_at = now``)."""
    from apps.events.mentoring import help_workflow
    from apps.events.mentoring.models import MentorNotificationIntent
    from tests.events.programme.mentoring.helpers import help_payload
    w = help_world(case, patch)
    seen = []
    patch.setattr(help_workflow, "notice_locked", lambda request, event, kind: (seen.append(kind), invoke(request, event, kind))[1])
    for at in probes(case)[1]:
        freeze(patch, at)
        row = help_workflow.create(actor=w.users[0], event_id=w.event.pk, payload=help_payload(w.team.pk)).row
        intent = MentorNotificationIntent.objects.get(request=row, kind="created")
        assert intent.available_at == at and seen[-1] == "created", (case.name, at)
        retire(row.pk)


def _shift(w):
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.mentoring.models import MentorProfile
    window = [{"starts_at": (w.end - 30 * DAY).isoformat(), "ends_at": (w.end + 30 * DAY).isoformat()}]
    EventRoleAssignment.objects.filter(pk__in=[r.pk for r in w.roles]).update(availability=window)
    MentorProfile.objects.filter(event=w.event).update(availability=window)


def command_mutate(case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring import help_workflow
    from apps.events.mentoring.models import EventHelpAction
    w = help_world(case, patch)
    _shift(w)
    for at, busy in zip(probes(case)[1], (True, False, False), strict=True):
        held = claimed_request(w, w.end)
        wanted = help_request(w)
        freeze(patch, at)
        try:
            help_workflow.command(actor=w.mentors[0], event_id=w.event.pk, help_id=wanted.pk, action="claim",
                                  payload={"operation_id": uuid4(), "expected_version": wanted.version})
            refused = False
        except ProgrammeError as error:
            assert error.detail["code"] == "mentor_busy", (case.name, at, error.detail)
            refused = True
        assert refused is busy, (case.name, at)
        assert EventHelpAction.objects.filter(request=held, kind="lease_expired").exists() is (not busy), (case.name, at)
        retire(held.pk, wanted.pk)


def escalate(invoke, case, patch):
    from apps.events.mentoring.models import MentorNotificationIntent
    w = help_world(case, patch)
    end = w.end
    quarter = timedelta(minutes=15)

    def check(got, want, row, at):
        assert got == want and MentorNotificationIntent.objects.filter(request=row, kind="attention").count() == want, (case.name, at, got)
    call = lambda row, at: invoke(event_id=w.event.pk)
    _each(patch, case, (0, 1, 1), lambda at: help_request(w, last_opened_at=end - quarter), call, check)
    _each(patch, case, (1, 0, 0), lambda at: help_request(w, last_opened_at=end - DAY, expires_at=end), call, check)
    set_event_window(w, starts_at=end - DAY, ends_at=end)
    _each(patch, case, (1, 0, 0), lambda at: help_request(w, last_opened_at=end - DAY, expires_at=None), call, check)


def _intent(w, row, kind, **values):
    from apps.events.mentoring.models import MentorNotificationIntent
    values.setdefault("generation", row.open_generation)
    return fill(MentorNotificationIntent, w.ctx, event=w.event, makerspace=w.space, request=row, kind=kind, **values)


def deliver_one(invoke, case, patch):
    w = help_world(case, patch)

    def check(got, want, intent, at):
        assert got is want, (case.name, at, got)
        intent.refresh_from_db()
        assert (intent.delivered_at == at) is want, (case.name, at)

    def build(at):
        return _intent(w, help_request(w), "attention", available_at=w.end, generation=99)
    _each(patch, case, (False, True, True), build, lambda intent, at: invoke(intent.pk), check, cleanup=lambda pk: None)


def _deliver_one():
    from apps.events.mentoring.notifications import deliver_one
    return deliver_one


def deliver_provider(invoke, case, patch):
    w = help_world(case, patch)
    _shift(w)

    def check(got, want, intent, at):
        assert got is True and bool(w.adapter.messages) is want, (case.name, at, w.adapter.messages)
        w.adapter.messages.clear()

    def build(at):
        return _intent(w, help_request(w, expires_at=w.end), "created", available_at=w.end - DAY)
    _each(patch, case, (True, False, False), build, lambda intent, at: invoke(intent.pk), check, cleanup=lambda pk: None)


def mentor_for(invoke, case, patch):
    from apps.events.contributions.errors import ProgrammeError
    from apps.events.mentoring.models import MentorProfile
    w = help_world(case, patch)
    window = [{"starts_at": (w.end - DAY).isoformat(), "ends_at": w.end.isoformat()}]
    MentorProfile.objects.filter(event=w.event).update(availability=window)
    for at, on_shift in zip(probes(case)[1], (True, False, False), strict=True):
        freeze(patch, at)
        try:
            assert invoke(w.mentors[0], w.event)[0].pk == w.roles[0].pk
            got = True
        except ProgrammeError as error:
            assert error.detail["code"] == "mentor_off_shift", (case.name, at)
            got = False
        assert got is on_shift, (case.name, at)


def visit_eligible(invoke, case, patch):
    from apps.events.mentoring.models import MentorProfile, MentorTeamAssignment
    w = help_world(case, patch)
    end, profile = w.end, MentorProfile.objects.get(assignment=w.roles[0])

    def peer(at_field):
        return fill(MentorTeamAssignment, w.ctx, event=w.event, makerspace=w.space, mentor_assignment=w.roles[1], team=w.team,
                    mode="manual", state="active", active_from=at_field, run_id=uuid4())
    call = lambda priority: invoke(assignment=w.roles[0], profile=profile, team_id=w.team.pk, skill_tags=("pcb",), priority_until=priority)
    for want, build, priority in (((True, False, False), lambda: peer(end), end + 30 * DAY), ((False, True, True), lambda: peer(end - DAY), end)):
        row = build()
        for at, expected in zip(probes(case)[1], want, strict=True):
            freeze(patch, at)
            assert call(priority) is expected, (case.name, at, priority)
        MentorTeamAssignment.objects.filter(pk=row.pk).update(state="ended", ended_at=end - DAY)


CASES = {
    key(_M + "help_expiry", "expire"): callable_case(key(_M + "help_expiry", "expire"), expire),
    key(_M + "help_expiry", "release_locked"): callable_case(key(_M + "help_expiry", "release_locked"), release_locked),
    key(_M + "projections", "help_request"): callable_case(key(_M + "projections", "help_request"), projection),
    key(_M + "help_workflow", "create.mutate"): lambda scenario, patch: create_mutate(scenario, patch),
    key(_M + "help_workflow", "command.mutate"): lambda scenario, patch: command_mutate(scenario, patch),
    key(_M + "help_workflow", "notice_locked"): callable_case(key(_M + "help_workflow", "notice_locked"), notice_locked),
    key(_M + "notifications", "escalate"): callable_case(key(_M + "notifications", "escalate"), escalate),
    key(_M + "notifications", "deliver_one"): callable_case(key(_M + "notifications", "deliver_one"), deliver_one),
    key(_M + "notifications", "deliver_one.provider"): lambda scenario, patch: deliver_provider(_deliver_one(), scenario, patch),
    key(_M + "policy", "mentor_for"): callable_case(key(_M + "policy", "mentor_for"), mentor_for),
    key(_M + "policy", "visit_eligible"): callable_case(key(_M + "policy", "visit_eligible"), visit_eligible),
}
DATABASE_CASES = set(CASES)
