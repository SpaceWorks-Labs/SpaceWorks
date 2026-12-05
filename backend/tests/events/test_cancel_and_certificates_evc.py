"""EVT-CITE: the event cancel route and the certificate revoke / reissue routes, driven over HTTP in each event state.

`admin-event-cancel` takes a published event to cancelled and refuses the other two states with the typed 409
(`services.cancel` allows only published -> cancelled). `admin-event-certificate-revoke` and `-reissue` live under
`/event-certificates/<pk>/` (not under `/events/<id>/certificates/`, which is another route): revoke applies in every
state, reissue creates the next revision on a published or completed event and is refused with 409 `invalid_transition`
on a cancelled one (`issuance.create_for_subject_locked`). Decision 1172: states are observed and pinned exactly.
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.models import Event
from apps.events.models_certificates import EventAttendanceCertificate
from tests.events.checkin_helpers import make_event, make_member, make_space, make_staff, register
from tests.events.test_event_state_certificates_evtgc import _world
from tests.idcards_best.certs.helpers import ended_event, issue

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


def _pair(response):
    return response.status_code, (response.data.get("code") if isinstance(response.data, dict) else None)


def _cancel_world(slug, status):
    if status == "completed":
        space, event = ended_event(slug)
    else:
        space = make_space(slug)
        event = make_event(space, status=status)
    client = APIClient()
    client.force_authenticate(make_staff(space))
    return space, event, client


def test_cancel_applies_to_a_published_event_and_writes_one_audit_row():
    space, event, client = _cancel_world("evc-cancel-pub", "published")
    response = client.post(reverse("admin-event-cancel", kwargs={"pk": event.pk}), {}, format="json")
    assert response.status_code == 200, response.data
    event.refresh_from_db()
    assert event.status == "cancelled"
    assert AuditLog.objects.filter(makerspace=space, action="event.cancelled", target_id=str(event.pk)).count() == 1


@pytest.mark.parametrize("status", ["cancelled", "completed"])
def test_cancel_is_refused_with_the_typed_409_on_a_terminal_event(status):
    space, event, client = _cancel_world(f"evc-cancel-{status}", status)
    response = client.post(reverse("admin-event-cancel", kwargs={"pk": event.pk}), {}, format="json")
    assert _pair(response) == (409, "invalid_transition"), response.data
    assert response.data["detail"] == f"Cannot transition event from {status} to cancelled."
    event.refresh_from_db()
    assert event.status == status
    assert not AuditLog.objects.filter(makerspace=space, action="event.cancelled", target_id=str(event.pk)).exists()


def _certificate(slug, status):
    _space, event, _staff, client, _attendee, registration = _world(slug, "published" if status == "cancelled" else status)
    cert = issue(event, "registration", registration.pk)
    if status == "cancelled":
        Event.objects.filter(pk=event.pk).update(status="cancelled")
    return event, client, cert


@pytest.mark.parametrize("status", ["published", "completed", "cancelled"])
def test_certificate_revoke_applies_in_every_event_state(status):
    event, client, cert = _certificate(f"evc-rev-{status}", status)
    response = client.post(reverse("admin-event-certificate-revoke", kwargs={"pk": cert.pk}),
                           {"reason": "staff_revoked"}, format="json")
    assert response.status_code == 200, response.data
    cert.refresh_from_db()
    assert (cert.status, cert.revocation_reason) == ("revoked", "staff_revoked")
    assert AuditLog.objects.filter(action="event.certificate_revoked", target_id=str(cert.pk)).count() == 1
    again = client.post(reverse("admin-event-certificate-revoke", kwargs={"pk": cert.pk}),
                        {"reason": "staff_revoked"}, format="json")
    assert _pair(again) == (409, "invalid_transition"), again.data


@pytest.mark.parametrize("status", ["published", "completed"])
def test_certificate_reissue_creates_the_next_revision_on_a_live_or_completed_event(status):
    event, client, cert = _certificate(f"evc-reiss-{status}", status)
    revoked = client.post(reverse("admin-event-certificate-revoke", kwargs={"pk": cert.pk}),
                          {"reason": "staff_revoked"}, format="json")
    assert revoked.status_code == 200, revoked.data
    response = client.post(reverse("admin-event-certificate-reissue", kwargs={"pk": cert.pk}), {}, format="json")
    assert response.status_code == 201, response.data
    fresh = EventAttendanceCertificate.objects.filter(event=event).exclude(status="revoked").get()
    assert fresh.revision == 2


def test_certificate_reissue_is_refused_on_a_cancelled_event_and_creates_nothing():
    event, client, cert = _certificate("evc-reiss-cancelled", "cancelled")
    revoked = client.post(reverse("admin-event-certificate-revoke", kwargs={"pk": cert.pk}),
                          {"reason": "staff_revoked"}, format="json")
    assert revoked.status_code == 200, revoked.data
    response = client.post(reverse("admin-event-certificate-reissue", kwargs={"pk": cert.pk}), {}, format="json")
    assert _pair(response) == (409, "invalid_transition"), response.data
    assert EventAttendanceCertificate.objects.filter(event=event).count() == 1
