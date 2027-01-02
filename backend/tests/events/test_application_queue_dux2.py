"""DEEP-UX-2: staff application queues filter by state and count every visible state."""
import base64

import pytest
from django.apps import apps
from django.urls import reverse

from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import prepare_admission, staff_world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
ROUTE = "events-programme-admin-applications"


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


def applicant(rows, username, state):
    event, space = rows["event"], rows["space"]
    user = make_member(space, username=username)
    registration = apps.get_model("events", "EventRegistration").objects.create(
        event=event, member=user, name=user.display_name, email=user.email, phone="1234567890")
    model = apps.get_model("events", "HackathonApplication")
    row, _ = model.objects.update_or_create(event=event, member=user, defaults={"state": state, "registration": registration})
    return row


def queue_world():
    space, client, foreign, rows = staff_world(False)
    first = prepare_admission(rows)
    first.state, first.registration = "submitted", rows["registration"]
    first.save(update_fields=["state", "registration"])
    made = {"submitted": first, "offered": applicant(rows, "dux2-offered", "offered"),
            "waitlisted": applicant(rows, "dux2-waitlisted", "waitlisted"),
            "withdrawn": applicant(rows, "dux2-withdrawn", "withdrawn")}
    return client, foreign, rows, made


def get(client, rows, **params):
    return client.get(reverse(ROUTE, kwargs={"pk": rows["event"].pk}), params)


def test_state_filter_lists_only_that_queue_and_counts_every_state():
    client, _foreign, rows, made = queue_world()
    response = get(client, rows, state="offered")
    assert response.status_code == 200, response.data
    assert [row["id"] for row in response.data["results"]] == [made["offered"].pk]
    assert response.data["count"] == 1
    counts = response.data["state_counts"]
    assert counts["submitted"] == 1 and counts["offered"] == 1 and counts["waitlisted"] == 1
    assert counts["withdrawn"] == 1 and counts["confirmed"] == 0 and "draft" not in counts


def test_comma_list_combines_states_and_no_filter_lists_everything():
    client, _foreign, rows, made = queue_world()
    closed = get(client, rows, state="declined,expired,withdrawn")
    assert [row["id"] for row in closed.data["results"]] == [made["withdrawn"].pk]
    everything = get(client, rows)
    assert everything.data["count"] == 4
    assert sum(everything.data["state_counts"].values()) == 4


def test_unknown_state_is_refused_not_ignored():
    client, _foreign, rows, _made = queue_world()
    response = get(client, rows, state="offered,draft")
    assert response.status_code == 400
    assert response.data["code"] == "invalid_filter"
    assert response.data["fields"] == {"state": ["draft"]}


def test_other_space_staff_still_cannot_read_the_queue():
    _client, foreign, rows, _made = queue_world()
    response = get(foreign, rows, state="offered")
    assert response.status_code in (403, 404)
    assert "results" not in response.data
