"""Round 9 constructor regressions: team and office-hour states come from the real writers."""
from types import SimpleNamespace

import pytest

from tests.census.adapters.d02_construction_keys import construction_keys
from tests.census.adapters.d02_team_world import teams, values_for
from tests.census.fixtures_census_D02 import no_network, replay_world, seed_context  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract,
              pytest.mark.area_events, pytest.mark.area_audit]
TEAM_VIEWS = "apps.events.hackathons.views_team_commands."


@pytest.fixture
def mentoring_world():
    from django.db import connection
    from tests.census.adapters.d02_dispatch import seeded_world
    from tests.encryption.conftest import enabled_encryption

    assert connection.get_autocommit() and not connection.in_atomic_block
    with enabled_encryption(), seed_context(transactional=True):
        yield seeded_world(active_event=True)


def _operation(owner, path="/member/x/"):
    return SimpleNamespace(view_key=owner, name="d02:round9", path=path, callback=None)


def _members(team):
    return set(team.memberships.filter(state="active").values_list("member_id", flat=True))


def test_leader_commands_start_from_a_real_request_and_a_real_second_member(replay_world):
    from apps.events.hackathons import serializers_commands as inputs

    world = replay_world
    with construction_keys(world.space):
        teams(_operation(TEAM_VIEWS + "DeclineRequestView"), world)
    team, request = world.objects["hackathon_team"], world.objects["join_request"]
    team.refresh_from_db()
    assert (request.state, request.team_id, team.seeking_members, team.leader_id) == (
        "requested", team.pk, True, world.actor.pk)
    assert _members(team) == {world.actor.pk}
    facts = values_for(_operation(TEAM_VIEWS + "DeclineRequestView"), inputs.DeclineRequestInput(), world, {})
    assert facts == {"request_id": request.pk}


def test_handover_remove_and_move_see_the_requester_as_an_active_member(replay_world):
    from apps.events.hackathons import serializers_commands as inputs

    world = replay_world
    with construction_keys(world.space):
        teams(_operation("apps.events.hackathons.views_admin_teams.OrganizerTeamMoveView"), world)
    team, other = world.objects["hackathon_team"], world.objects["other_team"]
    team.refresh_from_db()
    peer = world.objects["peer_user_id"]
    assert _members(team) == {world.actor.pk, peer}
    assert world.objects["join_request"].state == "active"
    assert (other.state, other.leader_id != world.actor.pk, other.pk != team.pk) == ("forming", True, True)
    move = values_for(_operation(""), inputs.TeamMoveInput(), world, {})
    assert move == {"member_id": peer, "to_team_id": other.pk}
    assert values_for(_operation(""), inputs.HandoverInput(), world, {}) == {"new_leader_id": peer}
    assert values_for(_operation(""), inputs.RemoveMemberInput(), world, {}) == {"member_id": peer}


def test_join_request_world_has_an_outside_caller_and_a_recruiting_team(replay_world):
    world = replay_world
    own = world.objects["hackathon_team"]
    with construction_keys(world.space):
        teams(_operation(TEAM_VIEWS + "JoinRequestView"), world)
    target = world.objects["hackathon_team"]
    own.refresh_from_db()
    assert (own.state, target.pk != own.pk, target.seeking_members, target.leader_id != world.actor.pk) == (
        "disbanded", True, True, True)
    assert world.actor.pk not in _members(target) and world.objects["team"] is target


def test_restore_world_holds_a_team_deleted_inside_the_undo_window(replay_world):
    world = replay_world
    with construction_keys(world.space):
        from tests.census.adapters.d02_family_f import RESTORE, restore_world
        restore_world(world, _operation("apps.events.hackathons.views_admin_teams.OrganizerTeamRestoreView", RESTORE), world.actor)
    # d02_family_f.restore_world deletes a SECOND team, led by a peer; the actor's own team stays intact.
    team = world.objects["d02f_restore_team"]
    team.refresh_from_db()
    assert (team.state, team.deleted_at is not None, team.deleted_snapshot["member_ids"], team.leader_id != world.actor.pk) == (
        "disbanded", True, [team.leader_id], True)
    assert world.objects["hackathon_team"].state != "disbanded"


def test_restore_brings_the_deleted_team_back_with_its_members(replay_world):
    """The restore route's own writer, from the state the world builds: the team is live again and its roster is whole."""
    from tests.census.adapters.d02_family_f import RESTORE, restore_world
    from tests.census.adapters.d02_workflow_worlds import envelope

    world = replay_world
    with construction_keys(world.space):
        restore_world(world, _operation("apps.events.hackathons.views_admin_teams.OrganizerTeamRestoreView", RESTORE), world.actor)
        team = world.objects["d02f_restore_team"]
        team.refresh_from_db()
        roster = list(team.deleted_snapshot["member_ids"])
        from apps.events.hackathons import team_moderation
        team_moderation.restore(event_id=world.objects["event"].pk, team_id=team.pk, actor=world.actor, data=envelope(team.version))
    team.refresh_from_db()
    assert (team.state, team.deleted_at, team.deleted_snapshot) == ("forming", None, {})
    assert roster and _members(team) == set(roster)


def test_office_hour_slot_and_booking_come_from_the_shift_and_booking_writers(mentoring_world):
    from tests.census.adapters.d02_mentoring_world import mentoring

    world = mentoring_world
    owner = "apps.events.mentoring.views_office_hours.OfficeHoursBookingCancelView"
    with construction_keys(world.space):
        mentoring(_operation(owner, "/api/member/events/booking_x/"), world)
    slot, booking, role = world.objects["slot"], world.objects["booking"], world.objects["role"]
    assert (slot.kind, slot.mentor_assignment_id, slot.state, slot.capacity) == ("office_hours", role.pk, "open", 2)
    assert (booking.state, booking.slot_id, booking.team_id, booking.booked_by_id,
            booking.mentor_assignment_id) == ("booked", slot.pk, world.objects["team"].pk,
                                              world.actor.pk, role.pk)
