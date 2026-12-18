"""CX9 WP2: artifact limits/replay, real signing and confirmed retention deletion."""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices.models import AdapterArtifact, AdapterBinding, AdapterCommand, AdapterWatch
from apps.devices.services_adapter_artifacts import purge_expired
from apps.evidence.storage import StorageUnavailable
from tests.machines.test_presign_admission_cx7_r2 import world as signing_world
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
# Independent public contract, deliberately not imported from the enforcement table.
KINDS = [("thumbnail", "image/jpeg", 5 * 2**20), ("preview", "image/png", 5 * 2**20),
         ("failure_snapshot", "image/jpeg", 5 * 2**20), ("timelapse", "video/mp4", 256 * 2**20),
         ("audio_recording", "audio/webm", 64 * 2**20), ("log_bundle", "application/zip", 10 * 2**20)]


def scenario(kind="thumbnail", content_type="image/jpeg", size=10):
    case = adapter_case("wp2-artifact", caps=("status", "artifact.upload", "media.stream", "media.audio", "diagnostics"))
    binding = AdapterBinding.objects.get(pk=case["binding_id"])
    data = {"operation_id": str(uuid4()), "binding_id": str(binding.pk), "kind": kind,
            "content_type": content_type, "size_bytes": size}
    if kind == "log_bundle":
        command = AdapterCommand.objects.create(makerspace=case["space"], device=case["device"], binding=binding,
            device_key_version=case["device"].key_version, capability="diagnostics", command="log_bundle",
            status="leased", lease_token_digest="a" * 64,
            lease_expires_at=timezone.now() + timedelta(minutes=1),
            created_by=case["manager"], expires_at=timezone.now() + timedelta(minutes=5))
        data["command_id"] = str(command.pk)
    if kind == "audio_recording":
        AdapterWatch.objects.create(makerspace=case["space"], binding=binding, viewer=case["manager"],
            audio=True, record=True, audio_notice_ack=True, expires_at=timezone.now() + timedelta(minutes=5))
    return case, data


def snapshot():
    return [list(model.objects.order_by("pk").values()) for model in (AdapterArtifact, AuditLog)]


@pytest.mark.parametrize("kind,content_type,maximum", KINDS)
@pytest.mark.parametrize("excess", [0, 1], ids=["maximum", "maximum-plus-one"])
def test_each_artifact_kind_inclusive_size_bound_and_no_refused_row(kind, content_type, maximum, excess, monkeypatch):
    case, data = scenario(kind, content_type, maximum + excess)
    signed = []
    def presign(*args, **kwargs):
        signed.append((args, kwargs))
        return {"url": "https://private.example.test/staging"}
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", presign)
    before = snapshot()
    response = case["sim"].post("artifacts", data)
    if excess:
        # The global 256 MiB schema bound precedes the per-kind policy bound.
        assert response_pair(response) == ((400, "invalid_payload") if kind == "timelapse" else (413, "artifact_too_large"))
        assert snapshot() == before
        assert signed == []
    else:
        assert response_pair(response) == (201, None)
        row = AdapterArtifact.objects.get(pk=response.data["artifact_id"])
        assert (row.kind, row.content_type, row.size_bytes, row.status) == (kind, content_type, maximum, "pending")
        assert len(signed) == 1
        assert AuditLog.objects.filter(action="devices.adapter_artifact_requested").count() == 1


@pytest.mark.parametrize("key", ["adapter_artifacts", "adapter_media_bytes"])
def test_artifact_new_operation_quota_refusal_keeps_rows_and_replay_uses_same_slot(key, monkeypatch):
    case, data = scenario()
    case["space"].resource_limit_overrides = {key: 1 if key == "adapter_artifacts" else 10}
    case["space"].save(update_fields=["resource_limit_overrides"])
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload", lambda *a, **kw: {"url": "https://private.test/stage"})
    first = case["sim"].post("artifacts", data)
    assert response_pair(first) == (201, None)
    before = snapshot()
    replay = case["sim"].post("artifacts", data)
    assert response_pair(replay) == (201, None)
    assert (replay.data["artifact_id"], replay.data["duplicate"]) == (first.data["artifact_id"], True)
    assert snapshot() == before
    with no_domain_writes():
        refused = case["sim"].post("artifacts", {**data, "operation_id": str(uuid4()), "size_bytes": 1})
    assert response_pair(refused) == (409, key + "_quota_reached")
    assert snapshot() == before
    assert AdapterArtifact.objects.count() == 1
    assert AuditLog.objects.filter(action="devices.adapter_artifact_requested").count() == 1


def test_real_artifact_presign_reserves_declared_bytes_and_signs_bounded_put(settings, monkeypatch):
    # Keep the real presign wrapper, namespace admission and signer. Only the S3 SDK
    # and operator's verified storage facts are doubled, as in the CX7 contract fixture.
    _, _, _, _, provider = signing_world(settings, monkeypatch)
    case, data = scenario(size=4)
    # Return an HTTP 500 as a response so the exact status assertion names the failure.
    case["sim"].client.raise_request_exception = False
    response = case["sim"].post("artifacts", data)
    assert response.status_code == 201, response.content[:300]
    assert response.data["upload"]["method"] == "PUT"
    assert response.data["upload"]["headers"]["Content-Length"] == "4"
    from apps.makerspaces.models import StorageQuotaReservation
    debt = StorageQuotaReservation.objects.get(object_key=response.data["object_key"])
    assert (debt.makerspace_id, debt.size_bytes, debt.converted, debt.released) == (case["space"].pk, 4, False, False)
    params = provider.generate_presigned_url.call_args.kwargs["Params"]
    assert (params["Key"], params["ContentLength"], params["IfNoneMatch"]) == (debt.staging_key, 4, "*")


@pytest.mark.parametrize("status", ["pending", "ready"])
def test_artifact_retention_keeps_metadata_until_both_keys_are_confirmed_and_audits_once(status, monkeypatch):
    case, _ = scenario()
    now = timezone.now()
    row = AdapterArtifact.objects.create(makerspace=case["space"], binding_id=case["binding_id"],
        operation_id=uuid4(), kind="thumbnail", content_type="image/jpeg", size_bytes=10,
        status=status, object_key="adapter-artifacts/retained", expires_at=now - timedelta(seconds=1))
    # A pending row is deliberately due through BOTH the expiry and abandoned rules.
    AdapterArtifact.objects.filter(pk=row.pk).update(created_at=now - timedelta(hours=3))
    attempts = []
    def unavailable(key):
        attempts.append(key)
        raise StorageUnavailable
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", unavailable)
    before = snapshot()
    assert purge_expired(now=now, space_id=case["space"].pk) == 0
    artifacts, audits = snapshot()
    assert artifacts == [{**prior, "purge_attempted_at": now} if prior["id"] == row.pk else prior
                         for prior in before[0]]
    assert audits[:-1] == before[1]
    assert (audits[-1]["action"], audits[-1]["meta"]) == (
        "devices.adapter_artifact_purge_failed", {"artifact_id": str(row.pk)})
    assert attempts == [row.object_key]
    confirmed = []
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", confirmed.append)
    retry_at = now + timedelta(hours=1)
    assert purge_expired(now=retry_at - timedelta(seconds=1), space_id=case["space"].pk) == 0
    assert confirmed == []
    assert purge_expired(now=retry_at, space_id=case["space"].pk) == 1
    row.refresh_from_db()
    assert (row.status, row.purged_at, row.size_bytes, row.content_type) == ("purged", retry_at, 10, "image/jpeg")
    assert confirmed == [row.object_key]
    assert AuditLog.objects.filter(action="devices.adapter_artifact_purged").count() == 1
    before = snapshot()
    assert purge_expired(now=retry_at, space_id=case["space"].pk) == 0
    assert snapshot() == before
