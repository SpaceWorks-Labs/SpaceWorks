"""Team requests, active members, a second team and a deleted team, all from the real team writers.

The shared world's actor already leads one forming team (``seed_programme``). Commands that
address a request, another member or another team start from the state the product itself reaches:
a peer with a confirmed place asks to join through ``join_request`` and the leader accepts through
``accept``. Nothing is inserted into a membership/invite row directly, so the one-active-team,
leader-guard and name constraints all run.
"""
from tests.census.adapters.d02_workflow_worlds import envelope

FAMILIES = (".views_team_commands.", ".views_teams.", ".views_admin_teams.", ".views_finder.")
NEEDS_REQUEST = {"AcceptView", "DeclineRequestView"}
NEEDS_MEMBER = {"HandoverView", "RemoveMemberView", "OrganizerTeamMoveView"}


def _confirmed_peer(world, label):
    from django.utils import timezone
    from apps.events.hackathons.admission_models import HackathonApplication
    from tests.events.checkin_helpers import make_member, register

    event, config = world.objects["event"], world.objects["hackathon_config"]
    person = make_member(world.space, "d02-team-" + label)
    registration = register(event, person)
    HackathonApplication.objects.create(
        event=event, member=person, registration=registration, state="confirmed", submitted_at=timezone.now(),
        coc_revision=config.coc_revision, coc_accepted_at=timezone.now(),
        answer_event_date_revision=event.event_date_revision)
    return person


def teams(operation, world):
    owner, label = operation.view_key, operation.view_key.rsplit(".", 1)[-1]
    if not any(part in owner for part in FAMILIES) or "hackathon_team" not in world.objects:
        return  # an admission-owner world holds no team; its constructor reason stays as it is
    from apps.events.hackathons import team_invitations, team_lifecycle, team_workflow

    event, actor, team = world.objects["event"], world.actor, world.objects["hackathon_team"]

    def update(row, person, **values):
        team_workflow.update(event_id=event.pk, team_id=row.pk, actor=person, data=envelope(row.version, **values))
        row.refresh_from_db()

    def leave():
        team_lifecycle.leave(event_id=event.pk, team_id=team.pk, actor=actor, data=envelope(team.version))
        team.refresh_from_db()

    if label in NEEDS_REQUEST | NEEDS_MEMBER:
        update(team, actor, seeking_members=True)
        peer = _confirmed_peer(world, "a")
        team_invitations.join_request(event_id=event.pk, team_id=team.pk, actor=peer, data=envelope(team.version))
        team.refresh_from_db()
        request = team.memberships.get(member=peer, state="requested")
        if label in NEEDS_MEMBER:
            team_invitations.accept(event_id=event.pk, team_id=team.pk, actor=actor,
                                    data=envelope(team.version, request_id=request.pk))
            team.refresh_from_db()
            request.refresh_from_db()
        # Only the id: a second User row in world.objects would make local_row(User) ambiguous.
        world.objects.update(peer_user_id=peer.pk, join_request=request)
    if label == "OrganizerTeamMoveView":
        other_leader = _confirmed_peer(world, "b")
        other = team_workflow.create(event_id=event.pk, actor=other_leader, data=envelope(name="D02 target team"))
        world.objects["other_team"] = other
    if label == "JoinRequestView":
        # The actor must stand outside every team, and the target must be seeking members.
        leader = _confirmed_peer(world, "leader")
        target = team_workflow.create(event_id=event.pk, actor=leader, data=envelope(
            name="D02 recruiting team", seeking_members=True))
        leave()
        world.objects.update(team=target, hackathon_team=target)
    if label == "TeamListView":
        leave()  # creating a team needs a caller who belongs to none
    # OrganizerTeamRestoreView: d02_family_f deletes a SECOND team (this team's name would be re-created by the programme seed).


def values_for(operation, serializer, world, bindings):
    from apps.events.hackathons.serializers_commands import (
        AcceptInput, DeclineRequestInput, FinderInput, HandoverInput, RemoveMemberInput, TeamMoveInput,
    )
    facts, objects = {}, world.objects
    if isinstance(serializer, (AcceptInput, DeclineRequestInput)) and "join_request" in objects:
        facts["request_id"] = objects["join_request"].pk
    if isinstance(serializer, HandoverInput) and "peer_user_id" in objects:
        facts["new_leader_id"] = objects["peer_user_id"]
    if isinstance(serializer, RemoveMemberInput) and "peer_user_id" in objects:
        facts["member_id"] = objects["peer_user_id"]
    if isinstance(serializer, TeamMoveInput) and "peer_user_id" in objects and "other_team" in objects:
        facts.update(member_id=objects["peer_user_id"], to_team_id=objects["other_team"].pk)
    if isinstance(serializer, FinderInput):
        facts["expected_version"] = 0  # no finder profile exists in the seeded world
    return facts
