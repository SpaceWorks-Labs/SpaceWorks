"""EVT-GAP-C: attendance confirmation and registration re-accept on a CLOSED event (cancelled, completed or ended).

Live proofs: `test_attendance_lists_cx11a_a4.py`. Both routes read the event's status and end time
(`attendance_confirmation.send`, `services_registration_state._decision_is_open`), so a closed event refuses
with a typed 409 and writes nothing (decision 1172).
"""
import base64
from datetime import timedelta

import pytest
from django.apps import apps
from django.utils import timezone

from tests.events.route_support_cx11a_a4 import exact, send
from tests.events.ticketing_helpers import open_event
from tests.modules.test_switch_matrix_objects_ev_world import world

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
A = "events-programme-admin-"
CLOSINGS = ["cancelled", "completed", "ended"]


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


def close(event, closing):
    if closing == "ended":
        now = timezone.now()
        event.starts_at, event.ends_at = now - timedelta(hours=3), now - timedelta(hours=1)
        event.save(update_fields=["starts_at", "ends_at"])
    else:
        event.status = closing
        event.save(update_fields=["status"])


@pytest.mark.parametrize("closing", CLOSINGS)
def test_attendance_confirmation_is_refused_event_closed_on_a_closed_event(closing):
    space, staff, _foreign, rows = world(False)
    event = rows["event"]
    close(event, closing)
    exact(send(staff, A + "attendance-confirmation", {"pk": event.pk}, {"kind": "confirmation"}), 409, "event_closed")
    assert not apps.get_model("events", "EventAttendanceRound").objects.filter(event=event).exists()
    assert not apps.get_model("events", "EventAttendanceReply").objects.filter(event=event).exists()
    assert not apps.get_model("audit", "AuditLog").objects.filter(makerspace=space, action="event.attendance.sent").exists()


@pytest.mark.parametrize("closing", CLOSINGS)
def test_reaccepting_a_declined_registration_is_refused_on_a_closed_event(closing):
    space, staff, _foreign, rows = world(False)
    event = open_event(space)
    registration = type(rows["registration"]).objects.create(
        event=event, member=rows["membership"].user, name="Ordinary registrant",
        email=rows["membership"].user.email, phone="1234567890", status="rejected")
    close(event, closing)
    exact(send(staff, A + "registration-reaccept", {"pk": event.pk, "registration_id": registration.pk}),
          409, "invalid_transition")
    registration.refresh_from_db()
    assert (registration.status, registration.version) == ("rejected", 1)
    assert not apps.get_model("audit", "AuditLog").objects.filter(
        makerspace=space, action="event.registration_reaccepted").exists()
