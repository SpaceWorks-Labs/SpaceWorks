"""DEEP-UX-2: the staff contributor list filters by state and role, counts states and names people."""
from uuid import uuid4

import pytest

from apps.events.contributions import ports as contributor_ports
from apps.events.contributions.models_roles import EventRoleAssignment
from apps.events.contributions.runtime import ContributorPorts
from tests.events.collab_helpers import client_for, make_staff
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.fixture(autouse=True)
def production_ports(monkeypatch, settings):
    settings.PII_ENCRYPTION_ENABLED = False
    monkeypatch.setattr(contributor_ports, "_adapter", ContributorPorts())


def world():
    space = event_space(f"dux2-{uuid4().hex[:6]}")
    space.enabled_features += ["events.volunteering", "events.mentoring", "events.hackathons"]
    space.save(update_fields=["enabled_features"])
    event = open_event(space)
    manager = make_staff(space, username=f"dux2-manager-{uuid4().hex[:6]}")
    rows = {}
    for key, role, state in (("applied", "volunteer", "applied"), ("approved", "volunteer", "approved"),
                             ("mentor", "mentor", "approved"), ("declined", "volunteer", "declined")):
        member = account(f"dux2-{key}-{uuid4().hex[:6]}")
        rows[key] = EventRoleAssignment.objects.create(event=event, makerspace=space, member=member, role=role, state=state)
    return event, client_for(manager), rows


def listed(client, event, **params):
    return client.get(f"/api/v1/admin/events/{event.pk}/roles/", params)


def test_state_queue_lists_one_state_counts_all_and_names_the_applicant():
    event, client, rows = world()
    response = listed(client, event, state="applied")
    assert response.status_code == 200, response.content
    assert [row["id"] for row in response.data["results"]] == [rows["applied"].pk]
    member = rows["applied"].member
    assert response.data["results"][0]["member_name"] == (member.display_name or member.username)
    counts = response.data["state_counts"]
    assert (counts["applied"], counts["approved"], counts["declined"], counts["revoked"]) == (1, 2, 1, 0)


def test_role_filter_narrows_rows_and_counts_together():
    event, client, rows = world()
    response = listed(client, event, role="mentor", state="approved")
    assert [row["id"] for row in response.data["results"]] == [rows["mentor"].pk]
    assert response.data["state_counts"]["approved"] == 1 and response.data["state_counts"]["applied"] == 0


def test_unknown_filter_values_are_refused():
    event, client, _rows = world()
    for params, field in (({"state": "pending"}, "state"), ({"role": "speaker"}, "role")):
        response = listed(client, event, **params)
        assert response.status_code == 400
        assert response.data["code"] == "invalid_filter" and field in response.data["fields"]
