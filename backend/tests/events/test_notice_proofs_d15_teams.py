"""D15 (decision 626): each team notice fires once, to its exact recipients, on its transition and never on a refusal.

Reuses the programme admission `world` (hackathon config, authority doubles); the team notice fan-out writes through
`team_notifications.emit`, which is recorded here as (event key, recipient id).
"""
import pytest
from django.http import Http404
from django.utils import timezone

from apps.events.hackathons import team_lifecycle, team_notifications
from apps.events.hackathons.admission_errors import ProgrammeError
from apps.events.hackathons.admission_rsvp import rsvp
from apps.events.hackathons.team_invitations import decline, invite, join_request
from apps.events.hackathons.team_lifecycle import leave, remove_member
from apps.events.hackathons.team_models import HackathonTeam, HackathonTeamMember
from apps.events.hackathons.team_moderation import reopen
from apps.events.hackathons.team_workflow import create
from tests.events.programme.admission.test_support import cmd, submitted, world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_notifications]


@pytest.fixture
def sent(monkeypatch):
    rows = []
    monkeypatch.setattr(team_notifications, "emit", lambda **kw: rows.append((kw["event"], kw["recipient"].pk)))
    return rows


def led(world, *, peer="active"):
    """A forming team led by `owner`; `other` holds the requested standing (`peer`) and a confirmed or offered application."""
    leader_app = submitted(world)
    leader_app.state = "confirmed"
    leader_app.save()
    other_app = submitted(world, world.other, state="confirmed") if peer else None
    team = create(event_id=world.event.pk, actor=world.owner, data=cmd(0, name="Makers"))
    if peer:
        HackathonTeamMember.objects.create(event=world.event, team=team, application=other_app, member=world.other,
            creator=world.other, state=peer, joined_at=timezone.now())
    team.refresh_from_db()
    return team, leader_app, other_app


def test_join_request_notifies_only_the_leader_once_and_a_duplicate_request_none(world, sent):
    world.config.finder_enabled = True
    world.config.save()
    team, _, _ = led(world, peer=None)
    submitted(world, world.other, state="confirmed")  # the requester needs a confirmed application of their own
    HackathonTeam.objects.filter(pk=team.pk).update(seeking_members=True)
    team.refresh_from_db()
    team = join_request(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=cmd(team.version))
    assert sent == [("team_join_requested", world.owner.pk)]
    with pytest.raises(ProgrammeError) as refused:
        join_request(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=cmd(team.version))
    assert refused.value.detail["code"] == "request_exists"
    assert sent == [("team_join_requested", world.owner.pk)]


def test_declining_a_request_notifies_only_the_requester_and_a_second_decline_none(world, sent):
    world.config.finder_enabled = True
    world.config.save()
    team, _, _ = led(world, peer="requested")
    request = HackathonTeamMember.objects.get(team=team, member=world.other)
    with pytest.raises(ProgrammeError) as refused:
        decline(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=cmd(team.version, request_id=request.pk))
    # A requester (state "requested") has no active membership, so no object standing:
    # the refusal is the concealed 404 (decisions 494/625), not leader_required.
    assert refused.value.detail["code"] == "not_found"
    assert sent == []
    decline(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, request_id=request.pk))
    assert sent == [("team_join_declined", world.other.pk)]
    team.refresh_from_db()
    with pytest.raises(Http404):
        decline(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, request_id=request.pk))
    assert sent == [("team_join_declined", world.other.pk)]


def test_a_member_leaving_tells_the_roster_once_and_a_replay_or_second_leave_none(world, sent):
    team, _, _ = led(world)
    body = cmd(team.version)
    leave(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=body)
    assert sorted(sent) == sorted([("team_membership_updated", world.owner.pk), ("team_membership_updated", world.other.pk)])
    leave(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=body)  # same operation: replayed, not re-sent
    assert len(sent) == 2
    team.refresh_from_db()
    with pytest.raises(Http404):
        leave(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=cmd(team.version))
    assert len(sent) == 2


def test_the_leader_leaving_tells_the_successor_about_leadership_once(world, sent):
    team, _, _ = led(world)
    leave(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version))
    team.refresh_from_db()
    assert team.leader_id == world.other.pk
    assert [row for row in sent if row[0] == "team_leadership_transferred"] == [("team_leadership_transferred", world.other.pk)]
    assert sorted(row for row in sent if row[0] == "team_membership_updated") == sorted(
        [("team_membership_updated", world.owner.pk), ("team_membership_updated", world.other.pk)])
    # The ex-leader is no longer an active member, so they cannot lead-and-leave again: nothing more is sent.
    count = len(sent)
    with pytest.raises(Http404):
        leave(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version))
    assert len(sent) == count


def test_removing_a_member_tells_only_that_member_and_removing_the_leader_none(world, sent, monkeypatch):
    monkeypatch.setattr(team_lifecycle, "require_moderation", lambda event: None)
    team, _, _ = led(world)
    with pytest.raises(ProgrammeError) as refused:
        remove_member(event_id=world.event.pk, team_id=team.pk, actor=world.owner,
                      data=cmd(team.version, member_id=world.owner.pk))
    assert refused.value.detail["code"] == "leader_cannot_be_removed"
    assert sent == []
    remove_member(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, member_id=world.other.pk))
    assert sent == [("team_member_removed", world.other.pk)]
    team.refresh_from_db()
    with pytest.raises(Http404):
        remove_member(event_id=world.event.pk, team_id=team.pk, actor=world.owner,
                      data=cmd(team.version, member_id=world.other.pk))
    assert sent == [("team_member_removed", world.other.pk)]


def test_an_ended_offer_tells_the_remaining_roster_about_eligibility_once_and_a_refusal_none(world, sent):
    team, _, other_app = led(world, peer="active")
    other_app.state = "offered"
    other_app.save()
    rsvp(event_id=world.event.pk, actor=world.other, data=cmd(other_app.version, decision="decline"))
    assert sent == [("team_eligibility_changed", world.owner.pk)]
    assert [n["kind"] for n in world.notices if n["kind"] == "team_eligibility_changed"] == ["team_eligibility_changed"]
    other_app.refresh_from_db()
    with pytest.raises(ProgrammeError) as refused:
        rsvp(event_id=world.event.pk, actor=world.other, data=cmd(other_app.version, decision="decline"))
    assert refused.value.detail["code"] == "invalid_transition"
    assert sent == [("team_eligibility_changed", world.owner.pk)]


def test_reopening_a_team_tells_every_active_member_once_and_a_bad_reason_none(world, sent):
    team, _, _ = led(world)
    with pytest.raises(ProgrammeError) as refused:
        reopen(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, reason_code="X"))
    assert refused.value.detail["code"] == "reason_required"
    assert sent == []
    reopen(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, reason_code="roster_fix"))
    assert sorted(sent) == sorted([("team_reopened", world.owner.pk), ("team_reopened", world.other.pk)])


def test_an_identified_invitation_notifies_the_verified_account_once_and_other_shapes_none(world, sent):
    team, _, _ = led(world, peer=None)
    invite(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version))  # share link: nobody identified
    team.refresh_from_db()
    invite(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, email=world.other.email))
    assert sent == []  # the address is not verified yet, so identity is never guessed
    world.other.email_verified_at = timezone.now()
    world.other.save(update_fields=["email_verified_at"])
    team.refresh_from_db()
    invite(event_id=world.event.pk, team_id=team.pk, actor=world.owner, data=cmd(team.version, email=world.other.email))
    assert sent == [("team_invited", world.other.pk)]
    team.refresh_from_db()
    with pytest.raises(ProgrammeError) as refused:
        invite(event_id=world.event.pk, team_id=team.pk, actor=world.other, data=cmd(team.version, email=world.other.email))
    # The invitee has no active membership on this team yet: a stranger has no object
    # standing, so the refusal is the concealed 404 (decisions 494/625), not leader_required.
    assert refused.value.detail["code"] == "not_found"
    assert sent == [("team_invited", world.other.pk)]
