"""Decision 591(g): member views that read events PII run inside an owner-bound read admission.

Under the decision-583 runtime fence an unadmitted read is the typed 500
events_admission_required. These are the always-reached member reads found by
enumerating the events member/public route registry: the v2 ticket QR and the ticket
PNG (credential unwrap + the registration's private name).
"""
import base64
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.events.models import EventRegistration
from tests.events.ticketing_helpers import account, event_space, open_event, signup
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]


@pytest.fixture(autouse=True)
def credential_keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


def _ticket_holder():
    space = event_space("r41-private-reads")
    schema = {"schema_version": 2, "form_id": "r41-ticket", "revision": 1, "questions": []}
    event, user = open_event(space, custom_form=schema), account("r41-holder")
    response = signup(event, user, operation_id=str(uuid4()), answers={},
        form={key: schema[key] for key in ("schema_version", "form_id", "revision")},
        event_date_revision=event.event_date_revision)
    assert response.status_code == 201, response.data
    registration = EventRegistration.objects.get(event=event, member=user)
    assert (registration.status, registration.credential_mode) == ("registered", "v2")
    return space, user, registration


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", ["member-event-checkin-qr", "member-event-ticket-png"])
def test_owner_reads_own_v2_ticket_inside_its_admission_and_others_get_404(route, native):
    space, user, registration = _ticket_holder()
    url = reverse(route, args=[space.pk, registration.pk])
    response = member_client(user, native).get(url)
    assert response.status_code == 200, getattr(response, "data", response.content[:200])
    assert response["Content-Type"] == ("image/svg+xml" if route.endswith("qr") else "image/png")
    assert response["Cache-Control"] == "private, no-store"
    outsider = member_client(account("r41-outsider"), native).get(url)
    assert response_pair(outsider) == (404, "not_found")


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_attendance_note_is_read_only_by_its_owner_and_the_switch_still_hides_it(native):
    from django.utils import timezone
    from apps.events.models_participation import EventAttendanceReply
    from tests.modules.test_switch_matrix_objects_ev_support import no_writes

    space, user, registration = _ticket_holder()
    original = list(space.enabled_features)
    space.enabled_features = sorted(set(original) | {"events.attendance_confirmation"})
    space.save(update_fields=["enabled_features"])
    reply = EventAttendanceReply.objects.create(makerspace=space, event=registration.event,
        registration=registration, asked_at=timezone.now(), answer="yes", note="Owner's private note")
    url = reverse("events-programme-member-attendance", args=[registration.event_id])
    client = member_client(user, native)
    with no_writes(http=True):
        result = client.get(url)
    assert response_pair(result) == (200, None), result.data
    assert (result.data["registration_id"], result.data["note"], result.data["answer"]) == (
        registration.pk, "Owner's private note", "yes")
    stranger = member_client(account("r41-note-outsider"), native)
    assert response_pair(stranger.get(url)) == (404, "not_found")
    space.enabled_features = [key for key in original if key != "events.attendance_confirmation"]
    space.save(update_fields=["enabled_features"])
    with no_writes(http=True):
        denied = client.get(url)
    assert response_pair(denied) == (404, "not_found")
    space.enabled_features = sorted(set(original) | {"events.attendance_confirmation"})
    space.save(update_fields=["enabled_features"])
    restored = client.get(url)
    assert response_pair(restored) == (200, None)
    assert restored.data == result.data
    reply.refresh_from_db()
    assert (reply.note, reply.answer) == ("Owner's private note", "yes")
