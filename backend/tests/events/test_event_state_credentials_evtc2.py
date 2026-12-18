"""EVT-GAP-C2: staff credential rotate and revoke by event state (published, completed, cancelled), exact effects (decision 1172).

Rotating issues a fresh generation through `credentials.workflow.require_eligible`, which accepts only a published or
completed event, so a cancelled event refuses it as 404 `not_found` and writes nothing. Revoking never reads the event status:
it retires the live generation with the audited `event.credential_revoked` row on every state.
Kept apart from the other state tests: the credential world needs real transactions and the credential key settings.
"""
import base64
from uuid import uuid4

import pytest
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.events.credentials.models import EventRegistrationCredential
from tests.events.programme.credentials.test_credentials import prepared

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.fixture(autouse=True)
def keys(settings):
    settings.EVENT_REGISTRATION_CREDENTIAL_KEY_VERSION = 1
    settings.EVENT_REGISTRATION_CREDENTIAL_KEYS = {"1": base64.b64encode(b"e" * 32).decode()}
    settings.EVENT_REGISTRATION_CREDENTIAL_DIGEST_KEY = base64.b64encode(b"d" * 32).decode()


def _rotate(client, event, registration):
    event.refresh_from_db()
    return client.post(f"/api/v1/admin/events/{event.pk}/registrations/{registration.pk}/credential/rotate/",
                       {"operation_id": str(uuid4()), "expected_version": event.version}, format="json")


def _revoke(client, event, registration):
    event.refresh_from_db()
    return client.post(f"/api/v1/admin/events/{event.pk}/registrations/{registration.pk}/credential/revoke/",
                       {"operation_id": str(uuid4()), "expected_version": event.version}, format="json")


def _world(status):
    event, operator, _member, registration, first = prepared()
    event.status = status
    event.save(update_fields=["status"])
    client = APIClient()
    client.force_authenticate(operator)
    return event, client, registration, first


@pytest.mark.parametrize("status", ["published", "completed"])
def test_rotate_then_revoke_apply_on_a_published_or_completed_event(status):
    event, client, registration, first = _world(status)
    rotated = _rotate(client, event, registration)
    assert rotated.status_code == 200, rotated.data
    assert (rotated.data["state"], rotated.data["credential_generation"]) == ("applied", 2)
    first.refresh_from_db()
    assert (first.revocation_reason, first.revoked_at is not None) == ("rotated", True)
    live = EventRegistrationCredential.objects.get(registration=registration, revoked_at__isnull=True)
    assert live.generation == 2
    revoked = _revoke(client, event, registration)
    assert revoked.status_code == 200, revoked.data
    assert (revoked.data["state"], revoked.data["credential_generation"]) == ("applied", None)
    live.refresh_from_db()
    assert (live.revocation_reason, live.revoked_at is not None) == ("lost_card", True)
    assert not EventRegistrationCredential.objects.filter(registration=registration, revoked_at__isnull=True).exists()
    assert AuditLog.objects.filter(action="event.credential_revoked", target_id=str(live.pk)).count() == 1


def test_rotate_is_refused_not_found_but_revoke_applies_on_a_cancelled_event():
    event, client, registration, first = _world("cancelled")
    refused = _rotate(client, event, registration)
    assert (refused.status_code, refused.data["code"]) == (404, "not_found"), refused.data
    assert EventRegistrationCredential.objects.filter(registration=registration).count() == 1
    first.refresh_from_db()
    assert first.revoked_at is None
    revoked = _revoke(client, event, registration)
    assert revoked.status_code == 200, revoked.data
    first.refresh_from_db()
    assert (first.revocation_reason, first.revoked_at is not None) == ("lost_card", True)
    assert AuditLog.objects.filter(action="event.credential_revoked", target_id=str(first.pk)).count() == 1
