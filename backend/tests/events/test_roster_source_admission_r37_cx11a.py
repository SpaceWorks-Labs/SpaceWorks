"""Roster names and usable credentials require current authority at both phases."""
from types import SimpleNamespace

import pytest
from django.core.cache import cache
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events import services_checkin_roster
from apps.events.badge_credentials import current_checkin_payload
from apps.events.credentials.preparation import prepare_event_credentials
from apps.events.services_checkin_sync import validated_lease
from apps.makerspaces.models import StationCredential
from tests.events.admission_support_r37_cx11a import loss_at, v2_registration
from tests.events.admitted_setup_r41_cx11a import admitted
from tests.events.test_authority_preparation_r35_cx11a import role
from tests.events.test_badge_print_phases_r36_cx11a import recipients, plaintext  # noqa: F401
from tests.events.test_station_badge_routes_cx5 import desk as station_desk, station_settings  # noqa: F401
from tests.events.test_event_checkin_station import STATION_HEADERS
from tests.modules.switch_matrix_object_helpers import client_for, response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("phase,cold", [("entry", False), ("entry", True), ("shared", True), ("locked", True)])
@pytest.mark.parametrize("mode", ["legacy", "v2"])
def test_roster_staff_active_downgrade_precedes_name_and_credential_projection(
        plaintext, station_desk, settings, monkeypatch, native, phase, cold, mode):
    space, event, actor, _, registration, _, _ = station_desk
    if mode == "v2":
        v2_registration(settings, event, actor, registration)
    world = SimpleNamespace(space=space, event=event, actor=actor)
    client = client_for(actor, space, native)
    url = reverse("admin-event-check-in-offline-roster", kwargs={"pk": event.pk})
    def send():
        cache.clear()
        return client.get(url)
    with recipients(world, registration, cold):
        with loss_at(monkeypatch, world, "services_checkin_roster.issue_roster", phase,
                     lambda: role(world, "inventory_manager"),
                     projection=[(services_checkin_roster, "minimum_roster")]):
            denied = send()
        assert response_pair(denied) == (403, "permission_denied"), denied.data
        assert AuditLog.objects.filter(makerspace=space, action="event.checkin_roster_downloaded").count() == 0
        role(world, "space_manager")
        restored = send()
        assert response_pair(restored) == (200, None), restored.data
        payload = restored.data
        assert len(payload["registrations"]) == 1
        row = payload["registrations"][0]
        # The v2 credential engine is events-owned: the expected token is derived through its real admission.
        with admitted(event, actor, command="services_checkin_roster.issue_roster", permission="check_in"),                 prepare_event_credentials([event.pk]):
            expected = current_checkin_payload(registration)
        assert (row["registration_id"], row["name"], row["checkin_token"]) == (
            registration.pk, registration.name, expected)
        lease = validated_lease(payload["lease_token"], event, kind="staff", actor=actor)
        assert lease["lease_id"] == str(payload["lease_id"])
        assert AuditLog.objects.filter(makerspace=space, action="event.checkin_roster_downloaded").count() == 1


def test_station_roster_retains_its_distinct_addressed_source(plaintext, station_desk, monkeypatch):
    space, event, actor, _, registration, credentials, client = station_desk
    world = SimpleNamespace(space=space, event=event, actor=actor)
    credential = StationCredential.objects.get(station__event_binding__event=event)
    def change():
        StationCredential.objects.filter(pk=credential.pk).update(is_enabled=False)
    url = reverse("event-check-in-station-roster", kwargs={"public_token": credentials["public_token"]})
    with recipients(world, registration, True):
        with loss_at(monkeypatch, world, "services_checkin_roster.issue_roster", "shared", change,
                     projection=[(services_checkin_roster, "minimum_roster")]):
            denied = client.get(url, **STATION_HEADERS)
        assert response_pair(denied) == (403, "permission_denied"), denied.data
        assert AuditLog.objects.filter(makerspace=space, action="event.checkin_roster_downloaded").count() == 0
        StationCredential.objects.filter(pk=credential.pk).update(is_enabled=True)
        cache.clear()
        restored = client.get(url, **STATION_HEADERS)
        assert response_pair(restored) == (200, None), restored.data
        assert restored.data["registrations"][0]["registration_id"] == registration.pk
        assert AuditLog.objects.filter(makerspace=space, action="event.checkin_roster_downloaded").count() == 1
