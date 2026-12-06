"""Receipt writers repeat source authority and owning switches before preparation."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.cache import cache

from apps.audit.models import AuditLog
from apps.events import badge_prints, services_capabilities
from apps.events.models import EventBadgePrint
from apps.makerspaces.models import StationCredential
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.test_authority_preparation_r35_cx11a import frozen, role
from tests.events.test_badge_print_phases_r36_cx11a import recipients, plaintext  # noqa: F401
from tests.events.test_station_badge_routes_cx5 import (
    desk as station_desk, call, body, station_settings,  # noqa: F401
)
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes
from tests.parity_0120.e_b2.helpers import live_event, register

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
@pytest.mark.parametrize("loss", ["authority", "events.id_cards", "events.badge_desk_print"])
def test_desk_receipt_refuses_active_downgrade_or_either_badge_switch_at_shared_admission(
        settings, monkeypatch, native, cold, loss):
    settings.PII_ENCRYPTION_ENABLED = False
    space, event, actor = live_event("r36-receipt")
    _, registration = register(space, event)
    world = SimpleNamespace(space=space, event=event, actor=actor)
    client = client_for(actor, space, native)
    data = {"receipts": [{"operation_id": str(uuid4()), "registration_id": registration.pk,
        "stock": "a6-portrait", "role": "attendee"}]}
    def send():
        cache.clear()
        return client.post(f"/api/v1/admin/events/{event.pk}/badges/print-receipts", data, format="json")
    original, seen, switches = services_capabilities.admit_capabilities, [], []
    def changed(target, command, **kwargs):
        if command != "badge_prints.record_receipts":
            return original(target, command, **kwargs)
        if loss == "authority":
            role(world, "inventory_manager")
        else:
            switches.append(disable(space, loss))
        before = frozen(world)
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            seen.append((before, calls))
            with no_writes(http=True):
                return original(target, command, **kwargs)
    def quota(*args, **kwargs):
        raise AssertionError("Historical receipts must not acquire the monthly print-start quota")
    monkeypatch.setattr(badge_prints, "check_print_start", quota)
    with recipients(world, registration, cold):
        with monkeypatch.context() as timing:
            timing.setattr(services_capabilities, "admit_capabilities", changed)
            denied = send()
        assert response_pair(denied) == ((403, "permission_denied") if loss == "authority" else (404, "feature_disabled")), denied.data
        assert len(seen) == 1 and seen[0][1] == [] and frozen(world) == seen[0][0]
        assert EventBadgePrint.objects.filter(event=event).count() == 0
        assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed").count() == 0
        if loss == "authority":
            role(world, "space_manager")
        else:
            restore(space, *switches[0])
        result = send()
        assert response_pair(result) == (200, None) and result.json() == {"recorded": 1, "duplicates": 0}
        replay = send()
        assert response_pair(replay) == (200, None) and replay.json() == {"recorded": 0, "duplicates": 1}
        changed_intent = {"receipts": [{**data["receipts"][0], "stock": "cr80-landscape"}]}
        cache.clear()
        with no_writes(http=True):
            conflict = client.post(f"/api/v1/admin/events/{event.pk}/badges/print-receipts", changed_intent, format="json")
        assert response_pair(conflict) == (409, "operation_conflict"), conflict.data
        assert EventBadgePrint.objects.filter(event=event, registration=registration, actor=actor, method="desk").count() == 1
        assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed").count() == 1


@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
def test_station_receipt_repeats_addressed_credential_admission_before_preparation(
        plaintext, station_desk, monkeypatch, cold):
    space, event, actor, _, registration, _, client = station_desk
    world, data = SimpleNamespace(space=space, event=event, actor=actor), body(station_desk)
    original, seen = services_capabilities.admit_capabilities, []
    credential = StationCredential.objects.get(station__event_binding__event=event)
    def changed(target, command, **kwargs):
        if command != "badge_prints.record_receipts":
            return original(target, command, **kwargs)
        StationCredential.objects.filter(pk=credential.pk).update(is_enabled=False)
        before = frozen(world)
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            seen.append((before, calls))
            with no_writes(http=True):
                return original(target, command, **kwargs)
    with recipients(world, registration, cold):
        with monkeypatch.context() as timing:
            timing.setattr(services_capabilities, "admit_capabilities", changed)
            cache.clear()
            denied = call(client, station_desk, "badge-receipts", data)
        assert response_pair(denied) == (403, "permission_denied"), denied.data
        assert len(seen) == 1 and seen[0][1] == [] and frozen(world) == seen[0][0]
        StationCredential.objects.filter(pk=credential.pk).update(is_enabled=True)
        cache.clear()
        result = call(client, station_desk, "badge-receipts", data)
        assert response_pair(result) == (200, None) and result.json() == {"recorded": 1, "duplicates": 0}
        assert EventBadgePrint.objects.filter(event=event, method="station", actor__isnull=True).count() == 1
        assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed").count() == 1
