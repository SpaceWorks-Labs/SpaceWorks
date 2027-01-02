"""EVT-GAP-C: mentor profile, help categories, conflicts, attention mute and team assignment runs by event state.

`mentoring/configuration_workflow.py` and `assignment_workflow.py` read the mentor, profile, team and assignment rows, never
`Event.status`, so a published, a cancelled and a completed event give the same exact effect (decision 1172).
"""
import pytest

from tests.events.route_helpers_cx11a_a3 import command, model, send
from tests.events.test_event_state_help_evtgc import _world
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
STATES = ["published", "cancelled", "completed"]


def _state(status):
    space, client, rows, event, _help, role = _world()
    event.status = status
    event.save(update_fields=["status"])
    return space, client, rows, event, role


@pytest.mark.parametrize("status", STATES)
def test_mentor_profile_help_category_conflict_and_mute_apply_in_every_event_state(status):
    space, client, rows, event, role = _state(status)
    kwargs = {"pk": event.pk}
    profile = rows["profile"]
    saved = send(client, "admin-mentor-profiles", {**kwargs, "assignment_id": role.pk},
                 command(profile.version, skills=["evtgc"], max_active_teams=3), "patch")
    assert response_pair(saved) == (200, None), saved.data
    profile.refresh_from_db()
    assert (profile.skills, profile.max_active_teams, profile.version) == (["evtgc"], 3, 2)
    created = send(client, "admin-help-types-list", kwargs, command(0, key="evtgc-type", label="EVTGC type"))
    assert response_pair(created) == (201, None), created.data
    help_type = model("EventHelpType").objects.get(event=event, key="evtgc-type")
    assert (help_type.label, help_type.version) == ("EVTGC type", 1)
    edited = send(client, "admin-help-types-detail", {**kwargs, "type_id": help_type.pk},
                  command(help_type.version, label="EVTGC edited type"), "patch")
    assert response_pair(edited) == (200, None), edited.data
    help_type.refresh_from_db()
    assert (help_type.label, help_type.version) == ("EVTGC edited type", 2)
    conflict = send(client, "admin-mentor-conflicts", kwargs, command(
        0, mentor_assignment_id=role.pk, team_id=rows["team"].pk, kind="declared", reason="EVTGC declared conflict"))
    assert response_pair(conflict) == (200, None), conflict.data
    row = model("MentorConflict").objects.get(event=event, mentor=role, team_id=rows["team"].pk)
    assert (row.kind, row.active, row.reason) == ("declared", True, "EVTGC declared conflict")
    muted = send(client, "admin-mentor-attention-mute", kwargs, command(0, minutes=30))
    assert response_pair(muted) == (200, None), muted.data
    assert muted.data["state"] == "muted" and muted.data["muted_until"] is not None


@pytest.mark.parametrize("status", STATES)
@pytest.mark.parametrize("route", ["admin-mentor-assignments-assign", "admin-mentor-assignments-list"])
def test_mentor_team_assignment_runs_apply_in_every_event_state(route, status):
    space, client, rows, event, role = _state(status)
    team = rows["team"]
    rows["mentor_assignment"].delete()
    event.refresh_from_db()
    body = {"team_ids": [team.pk], "mode": "manual", "manual": [{"team_id": team.pk, "mentor_assignment_id": role.pk}]}
    preview = send(client, "admin-mentor-assignments-preview", {"pk": event.pk}, command(event.version, **body))
    assert response_pair(preview) == (200, None), preview.data
    assert preview.data["assignments"] == [{"team_id": team.pk, "mentor_assignment_id": role.pk}]
    run = send(client, route, {"pk": event.pk}, command(event.version, **body))
    assert response_pair(run) == (201, None), run.data
    row = model("MentorTeamAssignment").objects.get(event=event, team=team)
    assert (row.mentor_assignment_id, row.state, row.mode) == (
        role.pk, "active" if route.endswith("assign") else "proposed", "manual")
