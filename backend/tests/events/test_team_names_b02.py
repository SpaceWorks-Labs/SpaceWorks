"""B02 F7: a team renamed to "Solo <application>" no longer blocks that applicant's confirmation."""
from types import SimpleNamespace

import pytest
from django.apps import apps

from apps.events.hackathons import team_workflow
from tests.events.checkin_helpers import make_member
from tests.events.programme.mentoring.helpers import led_team
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = pytest.mark.django_db


def test_solo_team_takes_the_next_free_name(monkeypatch):
    space, _client, _foreign, rows = world(False)
    event = rows["event"]
    member = make_member(space, username="b02-solo")
    application = apps.get_model("events", "HackathonApplication").objects.create(event=event, member=member)
    led_team(event, make_member(space, username="b02-squatter"), f"Solo {application.pk}")
    monkeypatch.setattr(team_workflow, "record", lambda *args, **kwargs: None)
    team = team_workflow.create_solo_locked(SimpleNamespace(event=event, actor=member), application)
    assert team.name == f"Solo {application.pk} (2)"
