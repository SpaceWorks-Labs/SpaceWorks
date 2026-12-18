"""EVT-FINISH-2 states cells (decisions 1123, 1172, 1232): the website session delay and the staff credential rotate / revoke,
driven by URL NAME (the earlier proofs built their paths from a variable base, which the citation-relevance guard cannot read).

* delay (event and series): a live event or series applies the delay (200); a cancelled or completed one is read-only, 400
  "Terminal events are read-only.", and the session keeps its delay (decision 1169, `services_website.locked_target`).
* credential rotate: a published or completed event issues generation 2 (200), a cancelled event answers 404 `not_found`
  and writes nothing; revoke never reads the event status, so it applies on all three and writes its one audit row.
"""
import base64
from uuid import uuid4

import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.credentials.models import EventRegistrationCredential
from apps.events.models import Event, EventSeries
from apps.events.models_website import EventSession
from tests.events.programme.credentials.test_credentials import prepared
from tests.events.test_states_website_evtb2 import TERMINAL, _event_world, _series_world, objects  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]
CLOSED = ["cancelled", "completed"]


@pytest.fixture
def keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


def _delay(client, page, minutes=15):
    if page.event_id:
        url = reverse("admin-event-website-delay", kwargs={"pk": page.event_id, "slug": "talk"})
    else:
        url = reverse("admin-series-website-delay", kwargs={"pk": page.series_id, "slug": "talk"})
    return client.post(url, {"delay_minutes": minutes}, format="json")


@pytest.mark.parametrize("world", [pytest.param(_event_world, id="event"), pytest.param(_series_world, id="series")])
def test_a_live_event_or_series_applies_a_session_delay(world, objects):  # noqa: F811
    client, _base, page = world("published")
    response = _delay(client, page)
    assert response.status_code == 200, response.data
    assert EventSession.objects.get(page=page, slug="talk").delay_minutes == 15


@pytest.mark.parametrize("status", CLOSED)
@pytest.mark.parametrize("world", [pytest.param(_event_world, id="event"), pytest.param(_series_world, id="series")])
def test_a_terminal_event_or_series_refuses_a_session_delay(world, status, objects):  # noqa: F811
    client, _base, page = world(status)
    response = _delay(client, page)
    assert response.status_code == 400 and TERMINAL in str(response.data), (response.status_code, response.data)
    assert EventSession.objects.get(page=page, slug="talk").delay_minutes == 0
    owner = (EventSeries if page.series_id else Event).objects.get(pk=page.series_id or page.event_id)
    assert owner.status == status


def _credential_world(status):
    event, operator, _member, registration, first = prepared()
    Event.objects.filter(pk=event.pk).update(status=status)
    client = APIClient()
    client.force_authenticate(operator)
    return event, client, registration, first


def _command(client, name, event, registration):
    event.refresh_from_db()
    url = reverse(name, kwargs={"pk": event.pk, "registration_id": registration.pk})
    return client.post(url, {"operation_id": str(uuid4()), "expected_version": event.version}, format="json")


@pytest.mark.parametrize("status", ["published", "completed"])
def test_a_credential_is_rotated_then_revoked_on_a_published_or_completed_event(status, keys):
    event, client, registration, first = _credential_world(status)
    rotated = _command(client, "events-programme-admin-registrations-credential-rotate", event, registration)
    assert rotated.status_code == 200, rotated.data
    assert (rotated.data["state"], rotated.data["credential_generation"]) == ("applied", 2)
    first.refresh_from_db()
    assert (first.revocation_reason, first.revoked_at is not None) == ("rotated", True)
    live = EventRegistrationCredential.objects.get(registration=registration, revoked_at__isnull=True)
    assert live.generation == 2
    revoked = _command(client, "events-programme-admin-registrations-credential-revoke", event, registration)
    assert revoked.status_code == 200, revoked.data
    assert (revoked.data["state"], revoked.data["credential_generation"]) == ("applied", None)
    live.refresh_from_db()
    assert (live.revocation_reason, live.revoked_at is not None) == ("lost_card", True)
    assert AuditLog.objects.filter(action="event.credential_revoked", target_id=str(live.pk)).count() == 1


def test_a_cancelled_event_refuses_a_credential_rotation_but_still_revokes(keys):
    event, client, registration, first = _credential_world("cancelled")
    refused = _command(client, "events-programme-admin-registrations-credential-rotate", event, registration)
    assert (refused.status_code, refused.data["code"]) == (404, "not_found"), refused.data
    assert EventRegistrationCredential.objects.filter(registration=registration).count() == 1
    first.refresh_from_db()
    assert first.revoked_at is None
    revoked = _command(client, "events-programme-admin-registrations-credential-revoke", event, registration)
    assert revoked.status_code == 200, revoked.data
    first.refresh_from_db()
    assert (first.revocation_reason, first.revoked_at is not None) == ("lost_card", True)
    assert AuditLog.objects.filter(action="event.credential_revoked", target_id=str(first.pk)).count() == 1
