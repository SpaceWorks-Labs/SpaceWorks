"""Staff snapshot retries and signed recording requests retain one durable effect."""
from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices.models import AdapterCommand, AdapterWatch
from apps.makerspaces.models_storage_reservations import StorageQuotaReservation
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.parity_0120.adapter_api.test_media_label_notify import watching

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices]
CASES = (
    "apps.devices.views_adapter_admin_more.AdapterWatchSnapshotView:POST",
    "apps.devices.views_adapter_more.AdapterMediaRecordingView:POST",
)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_snapshot_replay_keeps_one_command_and_refuses_a_different_watch(transport):
    case, opened = watching("d02-watch-snapshot")
    assert answer(opened) == (201, None), opened.data
    watch = AdapterWatch.objects.get(pk=opened.data["id"])
    actor, space = case["manager"], case["space"]
    # A second live watch on the same binding changes the URL-selected intent.
    other = AdapterWatch.objects.create(makerspace=space, binding=watch.binding, viewer=actor,
                                        expires_at=timezone.now() + timedelta(minutes=5))
    route = "devices:admin-adapter-watch-snapshot"
    path = reverse(route, args=[watch.pk])
    world = world_for(space, actor, watch=watch)
    request = prepare_replay(world, path, transport=transport)
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    assert request.body is None and request.headers["HTTP_IDEMPOTENCY_KEY"]
    different = replace(request, prepared=replace(request.prepared, url=reverse(route, args=[other.pk])))
    commands = AdapterCommand.objects.filter(binding=watch.binding, created_by=actor, command="snapshot")
    audits = AuditLog.objects.filter(makerspace=space, actor=actor, action="devices.adapter_command_queued")
    assert commands.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    command, receipt = commands.get(), audits.get()
    assert (first.data["id"], command.capability, command.params, command.status) == (
        str(command.pk), "media.snapshot", {"watch_id": str(watch.pk)}, "queued",
    )
    assert receipt.target_id == str(case["device"].pk)
    assert receipt.meta == {
        "device_id": str(case["device"].pk), "binding_id": str(watch.binding_id),
        "capability": "media.snapshot", "command": "snapshot", "command_id": str(command.pk),
    }
    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert commands.get().pk == command.pk and audits.get().pk == receipt.pk
    unchanged(before)


@pytest.mark.parametrize("capability", ["media.stream", "media.snapshot"])
def test_signed_recording_allows_only_one_reservation_per_watch(monkeypatch, settings, capability):
    settings.API_CLIENT_AUTH_REQUIRED = False
    signer = Mock(return_value={"url": "https://storage.example.test/upload", "fields": {}})
    monkeypatch.setattr("apps.devices.services_adapter_recording._presign", signer)
    case = adapter_case("d02-watch-recording", caps=("status", capability))
    opened = case["client"].post(reverse("devices:admin-adapter-watch-create", args=[case["binding_id"]]),
                                 {"reason": "record", "record": True}, format="json")
    assert answer(opened) == (201, None) and opened.data["record"] is True
    watch_id = opened.data["id"]
    path = f"media/{watch_id}/recording"
    space, device = case["space"], case["device"]
    key = f"adapter-recordings/{space.pk}/{watch_id}"
    body = {"content_type": "video/webm", "size_bytes": 123}
    audits = AuditLog.objects.filter(makerspace=space, actor=None, action="devices.adapter_watch_recording_stored")
    reservations = StorageQuotaReservation.objects.filter(makerspace=space, object_key=key)
    assert audits.count() == reservations.count() == 0

    first = case["sim"].post(path, body)
    assert answer(first) == (201, None), first.data
    watch = AdapterWatch.objects.get(pk=watch_id)
    receipt, reservation = audits.get(), reservations.get()
    assert (watch.recording_key, watch.recording_size_bytes, watch.recording_expires_at) == (
        key, body["size_bytes"], reservation.expires_at,
    )
    assert (reservation.staging_key, reservation.converted, reservation.released) == (f"staging/{key}", False, False)
    assert first.data == {
        "upload_url": "https://storage.example.test/upload", "fields": {}, "object_key": key,
        "method": "POST", "headers": {}, "expires_at": int(reservation.expires_at.timestamp()),
    }
    assert receipt.meta == {
        "device_id": str(device.pk), "device_name": device.name, "watch_id": str(watch.pk),
        "size_bytes": body["size_bytes"], "expires_at": reservation.expires_at.isoformat(),
    }

    for submitted in (body, {**body, "size_bytes": 124}):
        before = effects(signed=True, device_heartbeat=device.pk)
        duplicate = case["sim"].post(path, submitted)
        assert answer(duplicate) == (409, "recording_already_requested"), duplicate.data
        unchanged(before, signed=True)
    assert audits.get().pk == receipt.pk and reservations.get().pk == reservation.pk
    signer.assert_called_once_with(key, "video/webm", 123, min(settings.EVIDENCE_URL_TTL_SECONDS, 7 * 86400))
