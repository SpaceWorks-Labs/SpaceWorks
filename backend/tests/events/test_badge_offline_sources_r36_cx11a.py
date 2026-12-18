"""Offline receipt authority is the addressed lease plus its live actor/station."""
from functools import partial
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.audit.models import AuditLog
from apps.events import badge_prints, services_capabilities
from apps.events.checkin_tokens import build_lease
from apps.events.models import EventBadgePrint
from apps.events.services_station import resolve_session, STATION_COOKIE_NAME
from apps.makerspaces.models import StationCredential
from tests.events.preparation_helpers_r18_cx11a import block_all_preparation
from tests.events.test_authority_preparation_r35_cx11a import frozen, role
from tests.events.test_badge_print_phases_r36_cx11a import recipients, plaintext  # noqa: F401
from tests.events.test_station_badge_routes_cx5 import desk as station_desk, station_settings  # noqa: F401
from tests.events.test_event_checkin_station import STATION_HEADERS
from tests.modules.switch_gap_helpers_cx11a import restore
from tests.modules.switch_matrix_object_helpers import client_for, response_pair
from tests.modules.test_switch_matrix_objects_ev_support import disable, no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("source,native", [("staff", False), ("staff", True), ("station", False)])
@pytest.mark.parametrize("loss", ["source", "events.offline_checkin"])
@pytest.mark.parametrize("cold", [False, True], ids=["no-key", "encrypted-cold"])
def test_offline_sync_repeats_lease_and_current_source_at_receipt_admission(
        plaintext, station_desk, monkeypatch, source, native, loss, cold):
    space, event, manager, _, registration, credentials, station_client = station_desk
    world = SimpleNamespace(space=space, event=event, actor=manager)
    if source == "staff":
        lease, token = build_lease(event, kind="staff", actor_id=manager.pk)
        client = client_for(manager, space, native)
        url = reverse("admin-event-check-in-offline-sync", kwargs={"pk": event.pk})
        headers = {}
    else:
        _, credential, session = resolve_session(credentials["public_token"], station_client.cookies[STATION_COOKIE_NAME].value)
        lease, token = build_lease(event, kind="station", session_id=session, station_version=credential.version)
        client, headers = station_client, STATION_HEADERS
        url = reverse("event-check-in-station-sync", kwargs={"public_token": credentials["public_token"]})
    data = {"lease_token": token, "operations": [{"operation_id": str(uuid4()),
        "checkin_token": str(uuid4()), "reported_occurred_at": timezone.now().isoformat()}],
        "badge_receipts": [{"operation_id": str(uuid4()), "registration_id": registration.pk}]}
    original, seen, switches = services_capabilities.admit_capabilities, [], []
    credential_row = StationCredential.objects.get(station__event_binding__event=event)
    def changed(target, command, **kwargs):
        if command != "badge_prints.record_receipts":
            return original(target, command, **kwargs)
        if loss != "source":
            switches.append(disable(space, loss))
        elif source == "staff":
            role(world, "inventory_manager")
        else:
            StationCredential.objects.filter(pk=credential_row.pk).update(is_enabled=False)
        # The callback runs under dispatch RLS. Take both digests with the
        # same visibility so the complete payments and ledger comparison holds.
        from apps.tenant_rls.context import bind
        with bind(None):
            before = frozen(world)
        with monkeypatch.context() as blocked:
            calls = block_all_preparation(blocked)
            seen.append((before, calls))
            with no_writes(http=True):
                return original(target, command, **kwargs)
    def send():
        cache.clear()
        return client.post(url, data, format="json", **headers)
    with recipients(world, registration, cold):
        with monkeypatch.context() as timing:
            timing.setattr(services_capabilities, "admit_capabilities", changed)
            denied = send()
        assert response_pair(denied) == ((403, "permission_denied") if loss == "source" else (404, "feature_disabled")), denied.data
        assert len(seen) == 1 and seen[0][1] == [] and frozen(world) == seen[0][0]
        assert EventBadgePrint.objects.filter(event=event).count() == 0
        if loss != "source":
            restore(space, *switches[0])
        elif source == "staff":
            role(world, "space_manager")
        else:
            StationCredential.objects.filter(pk=credential_row.pk).update(is_enabled=True)
        restored = send()
        assert response_pair(restored) == (200, None), restored.data
        assert restored.data["results"][0]["outcome"] == "invalid_token"
        assert restored.data["badge_receipts"] == {"recorded": 1, "duplicates": 0}
        assert EventBadgePrint.objects.filter(event=event, method="offline").count() == 1
        assert AuditLog.objects.filter(makerspace=space, action="event_badge.printed").count() == 1


@pytest.mark.parametrize("field,value", [("event_id", -1), ("makerspace_id", -1),
    ("actor_id", -1), ("lease_id", "another-session"), ("station_version", -1), ("kind", "station")])
def test_receipt_writer_never_accepts_an_unbound_offline_lease(plaintext, station_desk, monkeypatch, field, value):
    space, event, actor, _, registration, _, _ = station_desk
    lease, _ = build_lease(event, kind="staff", actor_id=actor.pk)
    session = lease["lease_id"]
    lease[field] = value
    admission = partial(badge_prints.offline_receipt_admission, actor=actor, lease=lease,
        source="offline_sync", session_id=session, station_version=None)
    before = frozen(SimpleNamespace(space=space))
    calls = block_all_preparation(monkeypatch)
    with no_writes(), pytest.raises(PermissionDenied) as exc:
        badge_prints.record_receipts(event, [{"operation_id": uuid4(), "registration_id": registration.pk}],
            actor=actor, method="offline", source_revalidate=admission)
    assert (exc.value.status_code, exc.value.get_codes()) == (403, "permission_denied")
    assert calls == [] and frozen(SimpleNamespace(space=space)) == before
