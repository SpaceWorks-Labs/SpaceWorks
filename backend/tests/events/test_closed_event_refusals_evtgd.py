"""EVT-GAP-D: member programme commands that a CLOSED event (cancelled or completed) REFUSES, with the exact typed answer.

`test_closed_event_member_programme_evtgd.py` runs the success bodies on a closed event. These are the commands whose
contract differs once the event is closed. Each test reuses the live route test's own world and body (the event factory
is patched to create the event closed, and the live test's `cycle` is replaced by one that sends the request once),
then asserts the exact status and code and that NOTHING was written (the full domain row snapshot is unchanged).
"""
import base64
import sys
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events import checkin_helpers
from tests.events import test_application_member_routes_cx11a_a3 as application
from tests.events import test_contribution_member_routes_cx11a_a3 as contribution
from tests.events import test_shift_member_routes_cx11a_a3 as shift
from tests.events import test_team_routes_cx11a_a3 as team
from tests.events.checkin_helpers import make_member
from tests.events.route_helpers_cx11a_a3 import send
from tests.events.route_support_cx11a_a4 import exact, send as send4
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_world import domain_snapshot, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]
credential_keys = application.credential_keys


@pytest.fixture(params=CLOSED)
def closed(request, monkeypatch):
    original = checkin_helpers.make_event

    def make_closed(space, *args, **values):
        values.pop("status", None)
        return original(space, *args, status=request.param, **values)

    for module in list(sys.modules.values()):
        if getattr(module, "__name__", "").startswith("tests.") and getattr(module, "make_event", None) is original:
            monkeypatch.setattr(module, "make_event", make_closed)
    return request.param


def refuses(monkeypatch, module, expected):
    def once(space, client, route, kwargs, body, inspect, *, method="post", **_ignored):
        before = domain_snapshot()
        response = send(client, route, kwargs, body, method)
        assert response_pair(response) == expected, (route, getattr(response, "data", None))
        assert domain_snapshot() == before
    monkeypatch.setattr(module, "cycle", once)


@pytest.mark.parametrize("operation,expected", [
    ("patch", (409, "applications_closed")), ("submit", (409, "applications_closed")),
    ("rsvp", (409, "invalid_transition")),
])
def test_application_save_submit_and_rsvp_are_refused_on_a_closed_event(closed, monkeypatch, operation, expected):
    refuses(monkeypatch, application, expected)
    application.test_member_application_retains_exact_owner_effect_and_refuses_switch_off(operation, False)


@pytest.mark.parametrize("operation", ["create", "patch", "submit"])
def test_role_application_open_commands_are_refused_on_a_closed_event(closed, monkeypatch, operation):
    refuses(monkeypatch, contribution, (404, "not_found"))
    contribution.test_role_owner_effect_is_retained_and_each_switch_hides_only_its_surface(operation, "volunteer", False)


def test_shift_apply_is_refused_on_a_closed_event(closed, monkeypatch):
    refuses(monkeypatch, shift, (404, "not_found"))
    shift.test_shift_surface_keeps_signup_attendance_hours_and_refuses_disabled_effect("apply", False)


def test_team_handover_applies_on_a_closed_event(closed, monkeypatch):
    def once(space, client, route, kwargs, body, inspect, *, method="post", status=200, **_ignored):
        response = send(client, route, kwargs, body, method)
        assert response_pair(response) == (status, None), getattr(response, "data", None)
        inspect(response)
    monkeypatch.setattr(team, "cycle", once)
    team.test_team_command_retains_effect_and_replay_is_refused_before_receipts_off("handover", False)


@pytest.mark.parametrize("status", CLOSED)
def test_member_attendance_reply_is_refused_once_the_event_has_ended(status):
    """The staff round is sent while the event is upcoming; the member answers after it ended (or was cancelled)."""
    space, staff, _foreign, rows = world(False)
    event, registration = rows["event"], rows["registration"]
    settings = apps.get_model("events", "EventParticipationSettings").for_event(event)
    settings.attendance_free_on_no = False
    settings.save()
    exact(send4(staff, "events-programme-admin-attendance-confirmation", {"pk": event.pk}, {"kind": "confirmation"}), 201)
    reply = apps.get_model("events", "EventAttendanceReply").objects.get(registration=registration)
    now = timezone.now()
    event.status, event.starts_at, event.ends_at = status, now - timedelta(hours=3), now - timedelta(hours=1)
    event.save(update_fields=["status", "starts_at", "ends_at"])
    client = member_client(rows["membership"].user, False)
    before = domain_snapshot()
    refused = send4(client, "events-programme-member-attendance", {"pk": event.pk}, {"answer": "yes", "note": "too late"})
    assert response_pair(refused) == (409, "event_closed"), refused.data
    reply.refresh_from_db()
    assert reply.answer in ("", None) and reply.replied_at is None and domain_snapshot() == before
