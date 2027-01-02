"""Mentoring lists name teams and mentors beside their ids (screens-03 F4)."""
from types import SimpleNamespace

import pytest

from apps.events.mentoring.names import with_names
from apps.events.mentoring.serializers import AssignmentMappingSerializer
from apps.events.mentoring.serializers_operations import (AttentionSerializer, GenerositySerializer, NudgeSerializer,
                                                          RoundProgressSerializer)

EVENT = SimpleNamespace(pk=42, makerspace_id=3)


class _Rows:
    """A stand-in manager that records each lookup, so a query per row would show."""

    def __init__(self, rows, asked):
        self.rows, self.asked = rows, asked

    def filter(self, *, event, pk__in):
        assert event is EVENT
        self.asked.append(set(pk__in))
        return SimpleNamespace(values_list=lambda *_fields: [row for row in self.rows if row[0] in pk__in])


@pytest.fixture
def asked(monkeypatch):
    from apps.events.contributions.models_roles import EventRoleAssignment
    from apps.events.hackathons.team_models import HackathonTeam
    seen = {"teams": [], "mentors": []}
    monkeypatch.setattr(HackathonTeam, "objects", _Rows([(21, "Solar Kettle"), (22, "Bench B")], seen["teams"]))
    monkeypatch.setattr(EventRoleAssignment, "objects", _Rows([(81, 11), (82, 12)], seen["mentors"]))
    monkeypatch.setattr("apps.events.judging.people_names.with_people", lambda rows, **_kw: [
        {**row, "name": {11: "Asha Rao"}.get(row["member_id"], "")} for row in rows])
    return seen


def test_every_row_is_named_with_one_lookup_per_kind(asked):
    rows = with_names([{"team_id": 21, "mentor_assignment_id": 81}, {"team_id": 22, "mentor_assignment_id": 82},
                       {"team_id": 21, "mentor_assignment_id": 81}], actor=object(), event=EVENT)
    assert [row["team_name"] for row in rows] == ["Solar Kettle", "Bench B", "Solar Kettle"]
    assert [row["mentor_name"] for row in rows] == ["Asha Rao", "", "Asha Rao"]
    assert asked == {"teams": [{21, 22}], "mentors": [{81, 82}]}


def test_a_list_without_teams_asks_for_none(asked):
    rows = with_names([{"mentor_assignment_id": 81, "n": 3}], actor=object(), event=EVENT)
    assert rows == [{"mentor_assignment_id": 81, "n": 3, "mentor_name": "Asha Rao"}]
    assert asked["teams"] == []
    assert with_names([], actor=object(), event=EVENT) == []


@pytest.mark.parametrize("serializer,field", [
    (AssignmentMappingSerializer, "team_name"), (AssignmentMappingSerializer, "mentor_name"),
    (AttentionSerializer, "team_name"), (NudgeSerializer, "mentor_name"), (GenerositySerializer, "mentor_name"),
    (RoundProgressSerializer, "label")])
def test_the_documented_rows_carry_the_name(serializer, field):
    assert field in serializer().fields


@pytest.mark.django_db
def test_the_assignment_list_and_analytics_send_names(settings):
    from uuid import uuid4

    from rest_framework.test import APIClient

    from apps.events.mentoring import assignment_workflow
    from tests.events.collab_helpers import make_staff
    from tests.events.programme.mentoring.helpers import setup_help
    space, event, _, _, roles, team, _ = setup_help(settings)
    manager = make_staff(space)
    assignment_workflow.assign(actor=manager, event_id=event.pk, proposed=True, payload={
        "operation_id": uuid4(), "expected_version": getattr(event, "version", 1), "team_ids": [team.pk], "mode": "round_robin"})
    client = APIClient()
    client.force_authenticate(manager)
    row = client.get(f"/api/v1/admin/events/{event.pk}/mentor-assignments/").json()["results"][0]
    mentor = next(role for role in roles if role.pk == row["mentor_assignment_id"]).member
    assert (row["team_name"], row["mentor_name"]) == (team.name, mentor.display_name or mentor.username)
    assert client.get(f"/api/v1/admin/events/{event.pk}/mentor-analytics/").status_code == 200
