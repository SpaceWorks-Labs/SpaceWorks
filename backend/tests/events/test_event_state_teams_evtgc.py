"""EVT-GAP-C: staff team moderation (rename, move member, delete, restore) in each event state.

Team moderation reads the team's own state (forming/disbanded, version), never `Event.status`, so a published, a
cancelled and a completed event answer identically with the exact audited effect (decision 1172). Live proofs for
rename/delete/restore also exist in `test_admission_switch_receipt_order_cx11a.py` and
`test_nested_switch_commands_cx11a.py`; `team-move-member` had no HTTP proof in any state.
"""
import pytest
from django.apps import apps

from tests.events.checkin_helpers import make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.events.test_nested_switch_commands_cx11a import command, request
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _audit(space, actor, team, action):
    return apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, actor=actor, target_id=str(team.pk), action=action)


@pytest.mark.parametrize("status", STATES)
def test_rename_delete_and_restore_apply_in_every_event_state(status):
    space, client, _foreign, rows = world(False)
    event, actor = rows["event"], rows["role"].member
    team = led_team(event, make_member(space, username="evtgc-team-leader"), "EVTGC team")
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk, "team_id": team.pk}
    renamed = request(client, "team-rename", kwargs, command(name="EVTGC renamed"))
    assert response_pair(renamed) == (200, None), renamed.data
    team.refresh_from_db()
    assert (team.name, team.version) == ("EVTGC renamed", 2)
    assert _audit(space, actor, team, "event.hackathon.team_renamed_by_staff").count() == 1
    deleted = request(client, "team-delete", kwargs, command(expected_version=2))
    assert response_pair(deleted) == (200, None), deleted.data
    assert (deleted.data["state"], deleted.data["version"]) == ("disbanded", 3)
    restored = request(client, "team-restore", kwargs, command(expected_version=3))
    assert response_pair(restored) == (200, None), restored.data
    assert (restored.data["state"], restored.data["version"]) == ("forming", 4)
    assert _audit(space, actor, team, "event.hackathon.team_deleted").count() == 1
    assert _audit(space, actor, team, "event.hackathon.team_restored").count() == 1


@pytest.mark.parametrize("status", STATES)
def test_move_member_applies_in_every_event_state_and_refuses_the_same_team(status):
    space, client, _foreign, rows = world(False)
    event, actor = rows["event"], rows["role"].member
    mover = make_member(space, username="evtgc-mover")
    source = led_team(event, mover, "EVTGC source")
    target = led_team(event, make_member(space, username="evtgc-target-leader"), "EVTGC target")
    event.status = status
    event.save(update_fields=["status"])
    kwargs = {"pk": event.pk, "team_id": source.pk}
    same = request(client, "team-move-member", kwargs, command(member_id=mover.pk, to_team_id=source.pk))
    assert response_pair(same) == (400, "invalid_move"), same.data
    moved = request(client, "team-move-member", kwargs, command(member_id=mover.pk, to_team_id=target.pk))
    assert response_pair(moved) == (200, None), moved.data
    row = apps.get_model("events", "HackathonTeamMember").objects.get(member=mover, state="active")
    assert row.team_id == target.pk
    target.refresh_from_db()
    assert target.version == 2
    assert _audit(space, actor, row, "event.hackathon.team_member_moved").count() == 1


def test_move_member_to_the_team_they_had_asked_to_join():
    """B02 F3: the pending request used to collide with the moved row."""
    space, client, _foreign, rows = world(False)
    event = rows["event"]
    mover = make_member(space, username="b02-mover")
    source = led_team(event, mover, "B02 source")
    target = led_team(event, make_member(space, username="b02-target-leader"), "B02 target")
    members = apps.get_model("events", "HackathonTeamMember").objects
    held = members.get(team=source, member=mover)
    asked = members.create(event=event, team=target, member=mover, application=held.application, creator=mover,
                           state="requested")
    moved = request(client, "team-move-member", {"pk": event.pk, "team_id": source.pk},
                    command(member_id=mover.pk, to_team_id=target.pk))
    assert response_pair(moved) == (200, None), moved.data
    asked.refresh_from_db()
    assert asked.state == "declined" and members.get(member=mover, state="active").team_id == target.pk

