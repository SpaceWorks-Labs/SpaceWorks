"""Round 23 shard 01 (decisions 627, 760): hackathon team commands on the r17 admission world (``round11_r23_world.make_team``), New York space.

* ``team_invitations.invite``     the link expires at ``min(now + 7 elapsed days, event end, team_lock_at)`` (exact instant)
* ``team_invitations.accept``     a token is usable while ``now < expires_at`` (a link expiring AT the clock is already dead: 404)
* ``team_notifications.invite_eligible`` the invitation notice is deliverable only while ``now < expires_at`` and ``now < event end``
* ``team_lifecycle.lock`` -> ``team_workflow.lock_roster_locked``  the roster seals through the real command and stamps ``locked_at`` with the exact clock
* ``team_moderation.restore``     a deleted team is restored while ``now - deleted_at <= 5 minutes`` (inclusive)
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r23_world_census_D04 import (
    DAY, EDGE, HOUR, admission_world, cmd, freeze, make_team, offered, probes, register, set_window)
from tests.census.scenarios_census_D04 import key

_H = "events.hackathons."


def _refused(error, code):
    return error.detail["code"] == code


def invite(invoke, case, patch):
    w = admission_world(case, patch)
    for at in probes(case)[1]:
        for ends, lock, expected in ((at + 30 * DAY, None, at + 7 * DAY), (at + 3 * HOUR, None, at + 3 * HOUR),
                                     (at + 30 * DAY, at + 2 * HOUR, at + 2 * HOUR), (at + 30 * DAY, at + 9 * DAY, at + 7 * DAY)):
            set_window(w, at, ends=ends, lock=lock)
            team, leader, _ = make_team(w)
            freeze(patch, at)
            row, token = invoke(event_id=w.event.pk, team_id=team.pk, actor=leader, data=cmd(team.version))
            assert row.expires_at == expected and token, (case.name, at, ends, lock, row.expires_at)


def accept(invoke, case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.team_invitations import digest
    from apps.events.hackathons.team_models import HackathonTeamInvite
    w = admission_world(case, patch)
    set_window(w, w.end)
    team, leader, _ = make_team(w)
    for at, dead in zip(probes(case)[1], (False, True, True), strict=True):
        member = w.new_member()
        application = offered(w, state="confirmed", member=member, rsvp_due_at=None)
        register(application)
        HackathonTeamInvite.objects.create(team=team, token_digest=digest("tok-" + member.username, purpose="token"),
                                           expires_at=w.end, created_by=leader)
        freeze(patch, at)
        try:
            invoke(event_id=w.event.pk, team_id=team.pk, actor=member, data=cmd(token="tok-" + member.username))
            refused = False
        except ProgrammeError as error:
            assert _refused(error, "not_found"), (case.name, at, error.detail)
            refused = True
        assert refused is dead, (case.name, at)
        assert team.memberships.filter(member=member, state="active").exists() is (not dead), (case.name, at)


def invite_eligible(invoke, case, patch):
    from apps.accounts.models import User
    from apps.events.hackathons.team_invitations import digest
    from apps.events.hackathons.team_models import HackathonTeamInvite
    w = admission_world(case, patch)
    patch.setattr("apps.makerspaces.platform.feature_enabled", lambda *args, **kwargs: True)
    for event_late, expiry_late in ((True, False), (False, True)):
        set_window(w, w.end, ends=w.end + 30 * DAY if event_late else w.end)
        team, leader, _ = make_team(w)
        recipient = w.new_member()
        User.objects.filter(pk=recipient.pk).update(email_verified_at=w.end - 10 * DAY)
        recipient.refresh_from_db()
        row = HackathonTeamInvite.objects.create(team=team, token_digest=uuid4().hex * 2, created_by=leader,
            email_digest=digest(recipient.email.strip().lower(), purpose="email"),
            expires_at=w.end + 30 * DAY if expiry_late else w.end)
        envelope = NS(event="team_invited", revision="1", source_id=row.pk, context={"event_id": w.event.pk},
                      recipient_id=recipient.pk, makerspace_id=w.space.pk)
        for at, ok in zip(probes(case)[1], (True, False, False), strict=True):
            freeze(patch, at)
            assert bool(invoke(envelope)) is (ok and (event_late or at < w.end)), (case.name, at, event_late, expiry_late)


def lock_roster(invoke, case, patch):
    from apps.events.hackathons import team_lifecycle
    w = admission_world(case, patch)
    for at in probes(case)[1]:
        set_window(w, at, attendance_required=False, team_min=1, team_max=4)
        team, leader, application = make_team(w)
        register(application)
        freeze(patch, at)
        got = team_lifecycle.lock(event_id=w.event.pk, team_id=team.pk, actor=leader, data=cmd(team.version))
        got.refresh_from_db()
        assert (got.state, got.locked_at) == ("locked", at), (case.name, at, got.state, got.locked_at)


def restore(invoke, case, patch):
    from apps.events.hackathons.admission_errors import ProgrammeError
    from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
    w = admission_world(case, patch)
    patch.setattr("apps.events.hackathons.team_lifecycle.require_moderation", lambda event: None)
    patch.setattr("apps.events.hackathons.team_moderation.require_moderation", lambda event: None)
    for at in probes(case)[1]:
        set_window(w, at)
        for age, expired in ((timedelta(minutes=5), False), (timedelta(minutes=5) + EDGE, True)):
            team, leader, _ = make_team(w)
            HackathonTeamMember.objects.filter(team=team).update(state="removed", left_at=at - age)
            HackathonTeam.objects.filter(pk=team.pk).update(state="disbanded", deleted_at=at - age,
                                                            deleted_snapshot={"leader_id": leader.pk, "member_ids": [leader.pk]})
            team.refresh_from_db()
            freeze(patch, at)
            try:
                got = invoke(event_id=w.event.pk, team_id=team.pk, actor=w.owner, data=cmd(team.version))
                refused = False
            except ProgrammeError as error:
                assert _refused(error, "undo_expired"), (case.name, at, error.detail)
                refused = True
            assert refused is expired, (case.name, at, age)
            if not refused:
                assert got.state == "forming", (case.name, at)


def _case(module, name, exercise):
    operation = key(_H + module, name)
    return operation, callable_case(operation, exercise)


CASES = dict((
    _case("team_invitations", "invite", invite),
    _case("team_invitations", "accept", accept),
    _case("team_notifications", "invite_eligible", invite_eligible),
    _case("team_workflow", "lock_roster_locked", lock_roster),
    _case("team_moderation", "restore", restore),
))
DATABASE_CASES = set(CASES)
