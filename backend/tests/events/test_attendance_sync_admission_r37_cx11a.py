"""Valid attendance scans retain authenticated source and current signed deadline."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventCheckInEvent, EventRegistration
from apps.makerspaces.models import StationCredential
from tests.events.admission_support_r37_cx11a import loss_at, sync_source
from tests.events.test_authority_preparation_r35_cx11a import role
from tests.events.test_badge_print_phases_r36_cx11a import recipients, plaintext  # noqa: F401
from tests.events.test_station_badge_routes_cx5 import desk as station_desk, station_settings  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("source,native", [("staff", False), ("staff", True), ("station", False)])
@pytest.mark.parametrize("phase,cold", [("shared", False), ("shared", True), ("prepared", True)])
@pytest.mark.parametrize("loss", ["authority", "rotation", "deadline"])
def test_sync_valid_scan_rechecks_source_and_deadline_before_preparation_and_under_locks(
        plaintext, station_desk, monkeypatch, source, native, phase, cold, loss):
    space, event, actor, _, registration, credentials, _ = station_desk
    world = SimpleNamespace(space=space, event=event, actor=actor)
    lease, token, client, headers = sync_source(station_desk, source, native)
    url = reverse("admin-event-check-in-offline-sync", kwargs={"pk": event.pk}) if source == "staff" else reverse(
        "event-check-in-station-sync", kwargs={"public_token": credentials["public_token"]})
    now = timezone.now()
    data = {"lease_token": token, "operations": [{"operation_id": str(uuid4()),
        "checkin_token": str(registration.checkin_token), "reported_occurred_at": now.isoformat()}]}
    credential = StationCredential.objects.get(station__event_binding__event=event)
    original_now = timezone.now
    def change():
        if loss == "deadline":
            late = datetime.fromisoformat(lease["sync_deadline"]) + timedelta(microseconds=1)
            monkeypatch.setattr(timezone, "now", lambda: late)
        elif source == "staff":
            role(world, "inventory_manager")
        else:
            StationCredential.objects.filter(pk=credential.pk).update(**(
                {"version": credential.version + 1} if loss == "rotation" else {"is_enabled": False}))
    def send():
        cache.clear()
        return client.post(url, data, format="json", **headers)
    with recipients(world, registration, cold):
        before = (registration.version, registration.checkin_token)
        with loss_at(monkeypatch, world, "services_checkin.mark_attended_with_event", phase, change):
            denied = send()
        assert response_pair(denied) == ((410, "checkin_lease_expired") if loss == "deadline" else (403, "permission_denied")), denied.data
        registration.refresh_from_db()
        assert (registration.status, registration.version, registration.checkin_token) == ("registered", *before)
        assert EventCheckInEvent.objects.filter(event=event).count() == 0
        assert AuditLog.objects.filter(makerspace=space, action="event.registration_attended").count() == 0
        assert AuditLog.objects.filter(makerspace=space, action="event.checkin_sync_processed").count() == 0
        monkeypatch.setattr(timezone, "now", original_now)
        role(world, "space_manager")
        StationCredential.objects.filter(pk=credential.pk).update(is_enabled=True, version=credential.version)
        restored = send()
        assert response_pair(restored) == (200, None), restored.data
        assert restored.data["results"][0]["outcome"] == "applied"
        assert restored.data["results"][0]["registration_id"] == registration.pk
        assert list(EventRegistration.objects.filter(pk=registration.pk).values_list("status", "version")) == [("attended", before[0] + 1)]
        assert EventCheckInEvent.objects.filter(event=event, registration=registration).count() == 1
        assert AuditLog.objects.filter(makerspace=space, action="event.registration_attended").count() == 1
        assert AuditLog.objects.filter(makerspace=space, action="event.checkin_sync_processed").count() == 1
