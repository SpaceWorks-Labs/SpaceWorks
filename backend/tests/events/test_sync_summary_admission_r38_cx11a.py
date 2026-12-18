"""R25-3: no-op batches re-admit signed sources before their summary audit."""
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events import services_capabilities
from apps.events.models import EventCheckInEvent, EventRegistration
from apps.makerspaces.models import StationCredential
from tests.events.admission_support_r37_cx11a import sync_source
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.test_authority_preparation_r35_cx11a import role
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_badge_print_phases_r36_cx11a import plaintext, recipients  # noqa: F401
from tests.events.test_station_badge_routes_cx5 import desk as station_desk, station_settings  # noqa: F401
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.fixture(params=[False, True], ids=["no-key", "encrypted-cold-cache"])
def summary_desk(plaintext, station_desk, request):
    space, event, actor, _, registration, _, _ = station_desk
    with recipients(SimpleNamespace(space=space, event=event, actor=actor), registration, request.param):
        yield station_desk


@pytest.mark.parametrize("source,native", [("staff", False), ("staff", True), ("station", False)])
@pytest.mark.parametrize("outcome", ["invalid_token", "duplicate_operation", "already_attended"])
@pytest.mark.parametrize("loss", ["authority", "rotation", "deadline", "events", "events.offline_checkin"])
@pytest.mark.parametrize("phase", ["before-summary", "locked-summary"])
def test_noop_sync_summary_rechecks_live_source_without_preparing_private_material(
        summary_desk, monkeypatch, source, native, outcome, loss, phase):
    space, event, actor, _, registration, credentials, _ = summary_desk
    world = SimpleNamespace(space=space, event=event, actor=actor)
    lease, token, client, headers = sync_source(summary_desk, source, native)
    operation_id, now = uuid4(), timezone.now()
    if outcome in {"duplicate_operation", "already_attended"}:
        EventRegistration.objects.filter(pk=registration.pk).update(status="attended")
    if outcome == "duplicate_operation":
        EventCheckInEvent.objects.create(makerspace=space, event=event, registration=registration,
            operation_id=operation_id, source="online", attended_at=now, actor=actor)
    body = {"lease_token": token, "operations": [{"operation_id": str(operation_id),
        "checkin_token": "invalid" if outcome == "invalid_token" else str(registration.checkin_token),
        "reported_occurred_at": now.isoformat()}]}
    url = reverse("admin-event-check-in-offline-sync", kwargs={"pk": event.pk}) if source == "staff" else reverse(
        "event-check-in-station-sync", kwargs={"public_token": credentials["public_token"]})
    credential = StationCredential.objects.get(station__event_binding__event=event)
    original_now, modules, features = timezone.now, list(space.enabled_modules), list(space.enabled_features)
    attempts, observations = [], []
    def change():
        if loss == "deadline":
            late = datetime.fromisoformat(lease["sync_deadline"]) + timedelta(microseconds=1)
            monkeypatch.setattr(timezone, "now", lambda: late)
        elif loss in {"events", "events.offline_checkin"}:
            field, values = ("enabled_modules", modules) if loss == "events" else ("enabled_features", features)
            from apps.core.lock_order import makerspace_write_boundary

            with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
                setattr(space, field, [value for value in values if value != loss])
                space.save(update_fields=[field])
        elif source == "staff":
            role(world, "inventory_manager")
        else:
            StationCredential.objects.filter(pk=credential.pk).update(**(
                {"version": credential.version + 1} if loss == "rotation" else {"is_enabled": False}))
    original_admit = services_capabilities.admit_capabilities
    visits = []
    def admission(target, command, **kwargs):
        if command == "services_checkin_sync.synchronize":
            visits.append(command)
            if len(visits) == (2 if phase == "before-summary" else 3):
                change()
                before = retained(space)
                with monkeypatch.context() as blocked:
                    calls = block_all_preparation(blocked)
                    with no_writes():
                        try:
                            return original_admit(target, command, **kwargs)
                        finally:
                            attempts.extend(calls)
                            observations.append(retained(space) == before)
        return original_admit(target, command, **kwargs)
    before_checkins = list(EventCheckInEvent.objects.filter(event=event).values())
    with monkeypatch.context() as timing:
        timing.setattr(services_capabilities, "admit_capabilities", admission)
        cache.clear()
        denied = client.post(url, body, format="json", **headers)
    expected = (410, "checkin_lease_expired") if loss == "deadline" else (
        (404, "module_disabled" if loss == "events" else "feature_disabled")
        if loss in {"events", "events.offline_checkin"} else (403, "permission_denied"))
    assert response_pair(denied) == expected, denied.data
    assert observations == [True] and attempts == []
    assert list(EventCheckInEvent.objects.filter(event=event).values()) == before_checkins
    assert AuditLog.objects.filter(makerspace=space, action="event.checkin_sync_processed").count() == 0
    monkeypatch.setattr(timezone, "now", original_now)
    role(world, "space_manager")
    StationCredential.objects.filter(pk=credential.pk).update(is_enabled=True, version=credential.version)
    space.enabled_modules, space.enabled_features = modules, features
    space.save(update_fields=["enabled_modules", "enabled_features"])
    cache.clear()
    with monkeypatch.context() as blocked:
        calls = block_all_preparation(blocked)
        restored = client.post(url, body, format="json", **headers)
        assert calls == []
    assert response_pair(restored) == (200, None), restored.data
    assert restored.data["results"] == [{"operation_id": str(operation_id), "outcome": outcome}]
    assert AuditLog.objects.filter(makerspace=space, action="event.checkin_sync_processed").count() == 1
