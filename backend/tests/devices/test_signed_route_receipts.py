"""Scope regressions at real signed device routes with fresh transport nonces."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone as dt_timezone
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices.adapter_access import DIAGNOSTICS_SWITCH
from apps.devices.models import (
    AdapterAccessLog, AdapterArtifact, AdapterBinding, AdapterCommand, AdapterWatch, DeviceCommand, PrinterJob,
)
from apps.devices.report_replay import intent_sha256
from apps.devices.services_adapter_core import audit_adapter
from apps.devices.services_adapter_offline import RECONCILED
from apps.evidence.models import EvidencePhoto, EvidenceUploadFinalization
from apps.evidence.storage import EvidenceValidationResult
from apps.groupings.models_eligibility import EligibilityPolicy
from apps.makerspaces.models import MakerspaceMembership
from apps.operations.models import CloudObjectAccount, CloudObjectReservation, StorageCapabilityState
from apps.storage_capabilities import runtime
from apps.storage_capabilities.contracts import StorageIdentity
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.test_adapter_acks_census_D02 import _config, _offline
from tests.cloud.storage.test_contracts import contract
from tests.devices.adapter_named_mfin import call
from tests.devices.helpers import enroll
from tests.parity_0120.adapter_api.adapter_case import SimAdapter, adapter_case
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched, lease_and_ack
from tests.parity_0120.adapter_api.test_kiosk_checkout import kiosk, start, step, upload
from tests.parity_0120.adapter_api.test_media_label_notify import watching

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices]


def rotate(case):
    enrollment = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[case["device"].pk]))
    assert (enrollment.status_code, enrollment.data.get("code")) == (201, None)
    rotated, private, _ = enroll(enrollment.data)
    assert (rotated.status_code, rotated.data.get("code")) == (200, None)
    return SimAdapter(case["device"], private)


@pytest.mark.parametrize(("payload", "errors"), [
    pytest.param({"detail": "x" * 201}, ["$.version: required", "$.outcome: required", "$.detail: wrong length"],
                 id="oversized-detail-with-missing-fields"),
    pytest.param(
        {"detail": "x" * 201, **{f"extra_{i}": True for i in range(8)}},
        ["$.version: required", "$.outcome: required", "$.detail: wrong length",
         *(f"$.extra_{i}: unknown field" for i in range(7))],
        id="oversized-detail-keeps-its-position-at-error-cap",
    ),
    ({"detail": 123}, ["$.version: required", "$.outcome: required", "$.detail: expected string"]),
    ({"version": False, "outcome": "unknown", "detail": 123},
     ["$.version: expected integer", "$.outcome: not an allowed value", "$.detail: expected string"]),
])
def test_config_ack_reports_all_fields_when_no_version_can_address_a_receipt(payload, errors):
    case, _row = _config()
    before = effects(signed=True)
    reply = case["sim"].post("config/ack", payload)
    assert (reply.status_code, reply.data.get("code"), reply.data.get("errors")) == (400, "invalid_payload", errors)
    unchanged(before, signed=True)


@pytest.mark.parametrize("payload,expected", [
    ({}, (400, "invalid_payload")),
    ({"outcome": "unknown"}, (400, "invalid_payload")),
    ({"outcome": "applied", "detail": 123}, (400, "invalid_payload")),
    ({"outcome": "applied", "extra": True}, (400, "invalid_payload")),
    ({"outcome": "applied"}, (404, "not_found")),
    ({"outcome": "applied", "detail": "x" * 201}, (400, "invalid_payload")),
])
def test_config_ack_validates_reserved_and_unassigned_versions_identically(payload, expected):
    case, row = _config()
    ack = {"version": row.version, "outcome": "applied"}
    applied = case["sim"].post("config/ack", ack)
    assert (applied.status_code, applied.data.get("code"), applied.data) == (200, None, ack)
    before = effects(signed=True)
    changed = case["sim"].post("config/ack", {**ack, "outcome": "unknown"})
    assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)

    sim = rotate(case)
    replies = []
    for version in (row.version, row.version + 1):
        before = effects(signed=True)
        reply = sim.post("config/ack", {"version": version, **payload})
        assert (reply.status_code, reply.data.get("code")) == expected
        unchanged(before, signed=True)
        replies.append(reply.content)
    assert replies[0] == replies[1]


@pytest.mark.parametrize("limit,value,refusal", [
    ("adapter_artifacts", 1, (409, "adapter_artifacts_quota_reached")),
    ("adapter_media_bytes", 2 ** 21, (409, "adapter_media_bytes_quota_reached")),
    ("upload_bytes", 2 ** 20, (400, "upload_limit")),
    ("storage", 2 ** 21, (400, "limit_reached")),
    ("storage_public_images_bytes", 2 ** 21, (409, "storage_public_images_bytes_quota_reached")),
])
def test_rotated_artifact_key_gets_the_same_quota_refusal_as_an_unused_key(monkeypatch, limit, value, refusal):
    signer = Mock(return_value={"url": "https://private.test/stage"})
    monkeypatch.setattr("apps.private_uploads.presign", signer)
    case = adapter_case("rule-v-artifact-quota", caps=("status", "artifact.upload"))
    space = case["space"]
    body = {"operation_id": str(uuid4()), "binding_id": case["binding_id"], "kind": "thumbnail",
            "content_type": "image/jpeg", "size_bytes": 2 ** 21}
    first = case["sim"].post("artifacts", body)
    assert (first.status_code, first.data.get("code")) == (201, None)
    sim = rotate(case)
    space.resource_limit_overrides = {limit: value}
    space.save(update_fields=["resource_limit_overrides"])
    before = effects(signed=True)
    reserved = sim.post("artifacts", body)
    unchanged(before, signed=True)
    before = effects(signed=True)
    unused = sim.post("artifacts", {**body, "operation_id": str(uuid4())})
    for reply in (reserved, unused):
        assert (reply.status_code, reply.data.get("code")) == refusal
    assert reserved.content == unused.content
    unchanged(before, signed=True)
    assert signer.call_count == 1


@pytest.mark.parametrize("unavailable", ["capacity", "provider"])
def test_rotated_artifact_and_unused_key_share_storage_refusal(settings, monkeypatch, unavailable):
    case = adapter_case("rule-v-artifact-storage", caps=("status", "artifact.upload"))
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "free"
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    settings.FREE_MAX_PROMOTION_BYTES = 1024
    settings.FREE_OBJECT_CAP_BYTES = 10
    settings.STORAGE_PRESIGN_METHOD = "put"
    endpoint = "https://artifact-storage.test"
    identity = StorageIdentity.build(endpoint, "auto", settings.AWS_STORAGE_BUCKET_NAME)
    value = replace(contract(), identity=identity)
    provider = Mock(meta=SimpleNamespace(endpoint_url=endpoint, region_name="auto"))
    provider.generate_presigned_url.return_value = endpoint + "/upload"
    monkeypatch.setattr(runtime, "configured_contracts", lambda: {"private": value})
    monkeypatch.setattr("apps.machines.service_storage._client", lambda: provider)
    monkeypatch.setattr("apps.machines.service_storage._public_client", lambda: provider)
    StorageCapabilityState.objects.create(identity_fingerprint=identity.fingerprint,
        identity={"endpoint": identity.endpoint, "region": identity.region, "bucket": identity.bucket},
        logical_role="private", generation=value.generation, configuration_fingerprint=value.fingerprint,
        verified_at=timezone.now(), facts={"presign_methods": ["put"], "conditional_create": True,
                                           "put_conditional_presign": True})
    CloudObjectAccount.objects.create(identity=identity.fingerprint, used=6, sampled_at=timezone.now(), reason="")

    body = {"operation_id": str(uuid4()), "binding_id": case["binding_id"], "kind": "thumbnail",
            "content_type": "image/jpeg", "size_bytes": 4}
    first = case["sim"].post("artifacts", body)
    assert (first.status_code, first.data.get("code")) == (201, None)
    debt = CloudObjectReservation.objects.get(account_id=identity.fingerprint)
    assert (debt.state, debt.bytes) == ("reserved", 4)
    sim = rotate(case)
    if unavailable == "provider":
        settings.FREE_OBJECT_CAP_BYTES = 100
        StorageCapabilityState.objects.filter(identity_fingerprint=identity.fingerprint).update(
            verified_at=timezone.now() - timedelta(days=365))

    refusals = []
    for operation_id in (body["operation_id"], str(uuid4())):
        before = effects(signed=True)
        response = sim.post("artifacts", {**body, "operation_id": operation_id})
        assert (response.status_code, response.data.get("code")) == (503, "storage_unavailable")
        unchanged(before, signed=True)
        refusals.append(response.content)
    assert refusals[0] == refusals[1]
    assert provider.generate_presigned_url.call_count == 1


def test_legacy_uppercase_offline_operation_uses_the_server_audit_time():
    case, item = _offline()
    item["operation_id"] = "C51C5CB9-DB21-4CF5-A870-6C488B77F531"
    sim = rotate(case)
    case["device"].refresh_from_db()
    assert case["device"].key_version == 2
    AdapterAccessLog.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=item["binding_id"],
        credential_type="nfc", allowed=False, reason=item["reason"], offline=True,
        operation_id=item["operation_id"], created_at=datetime.fromtimestamp(item["decided_at"], tz=dt_timezone.utc),
        intent_sha256=intent_sha256({key: value for key, value in item.items() if key != "operation_id"}),
    )
    audit_adapter(case["space"], case["device"], RECONCILED, meta={
        "count": 1, "received_at": int(timezone.now().timestamp()), "operation_ids": [item["operation_id"]],
    })
    for operation_id in (item["operation_id"], item["operation_id"].lower()):
        before = effects(signed=True)
        reply = sim.post("access/offline-decisions", {"decisions": [{**item, "operation_id": operation_id}]})
        assert (reply.status_code, reply.data) == (200, {"results": [
            {"operation_id": operation_id, "result": "duplicate"},
        ]})
        unchanged(before, signed=True)

    new_sim = rotate(case)
    before = effects(signed=True)
    refused = new_sim.post("access/offline-decisions", {"decisions": [item]})
    assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)


def test_artifact_request_checks_stored_kind_before_replaying(monkeypatch):
    monkeypatch.setattr("apps.private_uploads.presign", lambda *args, **kwargs: {"url": "https://s.test/u"})
    case = adapter_case("rule-v-artifact-kind", caps=("status", "diagnostics", "artifact.upload"))
    requested = case["client"].post(reverse("devices:admin-adapter-log-bundle", args=[case["binding_id"]]))
    assert (requested.status_code, requested.data.get("code")) == (201, None)
    leased = case["sim"].post("commands/lease")
    assert (leased.status_code, leased.data.get("code")) == (200, None)
    body = {"operation_id": str(uuid4()), "binding_id": case["binding_id"], "kind": "log_bundle",
            "content_type": "application/gzip", "size_bytes": 100, "command_id": leased.data["command"]["command_id"],
            "captured_at": int(timezone.now().timestamp())}
    first = case["sim"].post("artifacts", body)
    assert (first.status_code, first.data.get("code")) == (201, None)
    artifact = AdapterArtifact.objects.get(pk=first.data["artifact_id"])
    monkeypatch.setattr("apps.machines.service_storage.finalize_upload", lambda *_: 100)
    done = case["sim"].post(f"artifacts/{artifact.pk}/complete")
    assert (done.status_code, done.data) == (200, {"artifact_id": str(artifact.pk), "status": "ready"})
    before = effects(signed=True)
    replay = case["sim"].post("artifacts", body)
    assert (replay.status_code, replay.data) == (201, {**done.data, "duplicate": True})
    unchanged(before, signed=True)
    before = effects(signed=True)
    changed_time = case["sim"].post("artifacts", {**body, "captured_at": body["captured_at"] - 1})
    assert (changed_time.status_code, changed_time.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)
    thumbnail = {key: value for key, value in body.items() if key != "command_id"}
    thumbnail.update(kind="thumbnail", content_type="image/jpeg")
    before = effects(signed=True)
    changed = case["sim"].post("artifacts", thumbnail)
    assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")
    unchanged(before, signed=True)

    space = case["space"]
    space.enabled_features.remove(DIAGNOSTICS_SWITCH)
    space.save(update_fields=["enabled_features"])
    for change, expected in (
        ({"content_type": "text/plain"}, (400, "content_type_not_allowed")),
        ({"size_bytes": 5 * 2 ** 20 + 1}, (413, "artifact_too_large")),
    ):
        invalid = {**thumbnail, **change}
        before = effects(signed=True)
        reserved = case["sim"].post("artifacts", invalid)
        unchanged(before, signed=True)
        before = effects(signed=True)
        unused = case["sim"].post("artifacts", {**invalid, "operation_id": str(uuid4())})
        assert (reserved.status_code, reserved.data.get("code")) == expected
        assert (unused.status_code, unused.data.get("code")) == expected
        assert reserved.content == unused.content
        unchanged(before, signed=True)
    for path, data, expected in (
        ("artifacts", thumbnail, (404, "not_found")),
        (f"artifacts/{artifact.pk}/complete", {}, (404, "not_found")),
        (f"artifacts/{artifact.pk}/complete", {"nested": ["bad\x00"]}, (400, "invalid_payload")),
    ):
        before = effects(signed=True)
        refused = case["sim"].post(path, data)
        assert (refused.status_code, refused.data.get("code")) == expected
        unchanged(before, signed=True)


@pytest.mark.parametrize("retire", ["delete", "disable", "remove_capability"])
def test_kiosk_session_rechecks_the_original_live_binding_for_every_operation(retire):
    case = kiosk("rule-v-kiosk-binding")
    opened = start(case)
    assert (opened.status_code, opened.data.get("code"), opened.data["allowed"]) == (201, None, True)
    sid = opened.data["session_id"]
    binding = AdapterBinding.objects.filter(pk=case["kiosk_binding"])
    if retire == "delete":
        binding.delete()
    elif retire == "disable":
        binding.update(enabled=False)
    else:
        binding.update(capabilities=[])
    body = {"qr_payload": case["qr"].payload}
    for action, verb, data in (
        ("scan", "POST", body), ("evidence", "POST", {"evidence_type": "issue", "content_type": "image/jpeg"}),
        ("issue", "POST", {**body, "evidence_id": 1}),
        ("return", "POST", {**body, "evidence_id": 1, "remark": "Complete"}), ("end", "DELETE", None),
    ):
        before = effects(signed=True)
        refused = call(case, f"devices:device-adapter-kiosk-{action}", [sid], data, method=verb)
        assert (refused.status_code, refused.data.get("code")) == (404, "not_found")
        unchanged(before, signed=True)


def test_adapter_command_ack_receipt_requires_original_lease_outcome_binding_and_key():
    case = adapter_case("rule-v-command-rotation")
    enqueued = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
                                   {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert (enqueued.status_code, enqueued.data.get("code")) == (201, None)
    leased = case["sim"].post("commands/lease")
    assert (leased.status_code, leased.data.get("code")) == (200, None)
    command = leased.data["command"]
    path = f"commands/{command['command_id']}/ack"
    body = {"lease_token": command["lease_token"], "outcome": "succeeded"}
    first = case["sim"].post(path, body)
    assert (first.status_code, first.data) == (200, {"command_id": command["command_id"], "status": "succeeded"})
    for retry, status, code in (
        (body, 200, None), ({**body, "lease_token": "a" * 40}, 409, "lease_mismatch"),
        ({**body, "outcome": "failed"}, 409, "operation_conflict"),
    ):
        before = effects(signed=True)
        reply = case["sim"].post(path, retry)
        assert (reply.status_code, reply.data.get("code")) == (status, code)
        unchanged(before, signed=True)

    binding = AdapterBinding.objects.filter(pk=case["binding_id"])
    binding.update(enabled=False)
    before = effects(signed=True)
    reply = case["sim"].post(path, body)
    assert (reply.status_code, reply.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)
    binding.update(enabled=True)

    sim = rotate(case)
    before = effects(signed=True)
    stale = sim.post(path, {**body, "lease_token": "a" * 40})
    assert (stale.status_code, stale.data.get("code")) == (404, "not_found")
    unchanged(before, signed=True)
    before = effects(signed=True)
    unknown = sim.post(f"commands/{uuid4()}/ack", body)
    assert (unknown.status_code, unknown.data.get("code"), unknown.content) == (404, "not_found", stale.content)
    unchanged(before, signed=True)


@pytest.mark.parametrize("lapsed", [False, True])
def test_adapter_ack_audits_proven_disabled_or_lapsed_commands(lapsed):
    case = adapter_case("disabled-leased-adapter-command", caps=("status", "diagnostics"))
    request = case["client"].post(reverse("devices:admin-adapter-log-bundle", args=[case["binding_id"]]))
    assert (request.status_code, request.data.get("code")) == (201, None)
    lease = case["sim"].post("commands/lease")
    assert (lease.status_code, lease.data.get("code")) == (200, None)
    command = lease.data["command"]
    path = f"commands/{command['command_id']}/ack"
    body = {"lease_token": command["lease_token"], "outcome": "succeeded"}
    row = AdapterCommand.objects.get(pk=command["command_id"])
    if lapsed:
        row.lease_expires_at = timezone.now() - timedelta(seconds=1)
        row.save(update_fields=["lease_expires_at"])
    else:
        case["space"].enabled_features.remove(DIAGNOSTICS_SWITCH)
        case["space"].save(update_fields=["enabled_features"])

    def refused(target, payload):
        # One signed request at a time: each admits its own nonce and changes nothing else.
        before = effects(signed=True)
        response = case["sim"].post(target, payload)
        unchanged(before, signed=True)
        return response

    wrong = {**body, "lease_token": "x" * 40}
    invalid = refused(path, wrong)
    assert (invalid.status_code, invalid.data.get("code")) == (409, "lease_mismatch")
    unknown = refused(f"commands/{uuid4()}/ack", wrong)
    assert (unknown.status_code, unknown.data.get("code")) == (404, "not_found")
    for payload in ({**wrong, "extra": True}, {"outcome": "succeeded"}, {}):
        unknown = refused(f"commands/{uuid4()}/ack", payload)
        invalid = refused(path, payload)
        assert (unknown.status_code, unknown.data.get("code")) == (400, "invalid_payload")
        assert (invalid.status_code, invalid.data.get("code"), invalid.content) == (400, "invalid_payload", unknown.content)
    response = case["sim"].post(path, body)
    row.refresh_from_db()
    if lapsed:
        assert (response.status_code, response.data.get("code")) == (410, "lease_expired")
        assert row.expires_at > timezone.now()
        assert (row.status, row.result_code, row.completed_at, row.lease_token_digest, row.lease_expires_at) == (
            "queued", "", None, None, None)
        audit = AuditLog.objects.get(action="devices.adapter_command_ack_refused", meta__command_id=str(row.pk))
        assert (audit.actor_id, audit.meta["reason"], audit.meta["reported_outcome"]) == (None, "lease_lapsed", "succeeded")
        assert not AuditLog.objects.filter(action="devices.adapter_command_delivery_failed",
                                           meta__command_id=str(row.pk)).exists()
        return
    # 4b226822e services_adapter_commands.py:171-198 validates and accepts a live lease after its switch closes.
    assert (response.status_code, response.data.get("code")) == (200, None)
    assert (row.status, row.result_code, row.lease_token_digest) == ("succeeded", "", None)
    assert row.completed_at is not None
    audit = AuditLog.objects.get(action="devices.adapter_command_acked", meta__command_id=str(row.pk))
    assert (audit.actor_id, audit.meta["outcome"]) == (None, "succeeded")


def test_adapter_job_ack_keeps_the_lease_ack_after_a_vendor_id_collision():
    case = dispatched("ack-external-collision")
    job = PrinterJob.objects.get(pk=case["job_id"])
    previous = DeviceCommand.objects.create(makerspace=case["space"], device=case["device"], kind="adapter_job",
                                             device_key_version=case["device"].key_version, status="cancelled")
    PrinterJob.objects.create(
        makerspace=case["space"], device=case["device"], command=previous, machine=case["machine"],
        service_request=case["request"], machine_id_snapshot=job.machine_id, machine_name=job.machine_name,
        service_request_id_snapshot=job.service_request_id, service_request_name=job.service_request_name,
        external_job_id="used-id", state="cancelled")
    leased = case["sim"].post("jobs/lease")
    assert (leased.status_code, leased.data.get("code"), leased.data["job"]["job_id"]) == (200, None, str(job.pk))
    path = f"jobs/{job.pk}/ack"
    body = {"lease_token": leased.data["job"]["lease_token"], "external_job_id": "used-id"}
    refused = case["sim"].post(path, body)
    assert (refused.status_code, refused.data.get("code")) == (409, "external_job_in_use")
    pending_id = job.external_job_id
    job.refresh_from_db()
    assert (job.command.status, job.external_job_id) == ("acknowledged", pending_id)
    audits = AuditLog.objects.filter(action="devices.command_acknowledged", meta__command_id=str(job.command_id))
    assert audits.count() == 1
    retried = case["sim"].post(path, {**body, "external_job_id": "new-id"})
    assert (retried.status_code, retried.data.get("code"), retried.data["status"]) == (200, None, "acknowledged")
    job.refresh_from_db()
    assert (job.external_job_id, audits.count()) == ("new-id", 1)


def test_rotated_credential_cannot_read_or_signal_the_previous_watch(settings):
    settings.ADAPTER_TURN_URLS = ["turn:media.example.test"]
    settings.ADAPTER_TURN_SECRET = "test-turn-key"
    case, opened = watching("rule-v-watch-rotation")
    assert (opened.status_code, opened.data.get("code")) == (201, None)
    watch = opened.data["id"]
    viewer = f"/api/v1/member/adapter-watch/{watch}/signal"
    offered = case["client"].post(viewer, {"kind": "offer", "sdp": "v=0"}, format="json")
    assert (offered.status_code, offered.data.get("code")) == (201, None)
    path = f"media/{watch}/signal"
    polled = case["sim"].get(path)
    assert (polled.status_code, polled.data.get("code")) == (200, None)
    assert polled.data["signals"][0]["kind"] == "offer" and polled.data["ice_servers"]
    sim = rotate(case)
    signals = AdapterWatch.objects.get(pk=watch).signals
    missing = f"media/{uuid4()}/signal"
    for send in (sim.get, lambda url: sim.post(url, {"kind": "answer", "sdp": "v=0"})):
        before = effects(signed=True)
        stale = send(path)
        assert (stale.status_code, stale.data.get("code")) == (404, "not_found")
        unchanged(before, signed=True)
        before = effects(signed=True)
        unknown = send(missing)
        assert (unknown.status_code, unknown.data.get("code"), unknown.content) == (404, "not_found", stale.content)
        unchanged(before, signed=True)
    assert AdapterWatch.objects.get(pk=watch).signals == signals

    reopened = case["client"].post(reverse("devices:admin-adapter-watch-create", args=[case["binding_id"]]),
                                   {"reason": "after rotation"}, format="json")
    assert (reopened.status_code, reopened.data.get("code")) == (201, None)
    assert reopened.data["id"] != watch
    fresh = sim.get(f"media/{reopened.data['id']}/signal")
    assert (fresh.status_code, fresh.data.get("code"), fresh.data["signals"]) == (200, None, [])


@pytest.mark.parametrize("fail_audit", [False, True])
def test_retired_machine_delivery_failure_and_audit_commit_together(monkeypatch, fail_audit):
    from apps.devices import services_adapter_commands
    from apps.machines.services import retire_machine

    case = adapter_case("rule-v-retired-delivery")
    enqueued = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
                                   {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert (enqueued.status_code, enqueued.data.get("code")) == (201, None)
    command = AdapterCommand.objects.get(pk=enqueued.data["id"])
    retire_machine(case["machine"], case["manager"])
    audits = AuditLog.objects.filter(makerspace=case["space"], action="devices.adapter_command_delivery_failed",
                                    meta__command_id=str(command.pk))
    if fail_audit:
        monkeypatch.setattr(services_adapter_commands, "audit_adapter", Mock(side_effect=RuntimeError("audit failed")))
        with pytest.raises(RuntimeError, match="audit failed"):
            case["sim"].post("commands/lease")
        command.refresh_from_db()
        assert (command.status, command.completed_at, audits.count()) == ("queued", None, 0)
        return
    lease = case["sim"].post("commands/lease")
    assert (lease.status_code, lease.data.get("code"), lease.data["command"]) == (200, None, None)
    command.refresh_from_db()
    assert (command.status, command.result_code) == ("failed", "binding_unavailable")
    receipt = audits.get()
    assert receipt.actor_id is None and receipt.target_id == str(case["device"].pk)
    assert (receipt.meta["binding_id"], receipt.meta["reason"]) == (case["binding_id"], "binding_unavailable")
    again = case["sim"].post("commands/lease")
    assert (again.status_code, again.data.get("code"), again.data["command"]) == (200, None, None)
    assert audits.count() == 1


@pytest.mark.parametrize("leased", [False, True])
def test_adapter_command_expiry_and_audit_commit_together(monkeypatch, leased):
    from apps.devices import services_adapter_commands

    case = adapter_case("rule-v-command-expiry")
    enqueued = case["client"].post(reverse("devices:admin-adapter-binding-command", args=[case["binding_id"]]),
                                   {"capability": "control", "command": "pause", "params": {}}, format="json")
    assert (enqueued.status_code, enqueued.data.get("code")) == (201, None)
    command_id = enqueued.data["id"]
    if leased:
        response = case["sim"].post("commands/lease")
        assert (response.status_code, response.data.get("code"), response.data["command"]["command_id"]) == (
            200, None, command_id)
    rows = AdapterCommand.objects.filter(pk=command_id)
    rows.update(expires_at=timezone.now() - timedelta(seconds=1))
    audits = AuditLog.objects.filter(makerspace=case["space"], action="devices.adapter_command_expired",
                                    meta__command_id=command_id)

    with monkeypatch.context() as patched:
        patched.setattr(services_adapter_commands, "audit_adapter", Mock(side_effect=RuntimeError("audit failed")))
        with pytest.raises(RuntimeError, match="audit failed"):
            case["sim"].post("commands/lease")
    assert (rows.get().status, audits.count()) == ("leased" if leased else "queued", 0)

    for _ in range(2):
        response = case["sim"].post("commands/lease")
        assert (response.status_code, response.data.get("code"), response.data["command"]) == (200, None, None)
    row, receipt = rows.get(), audits.get()
    assert (row.status, row.result_code, row.lease_token_digest, row.lease_expires_at) == ("expired", "expired", None, None)
    assert row.completed_at is not None
    assert (receipt.actor_id, receipt.target_id, receipt.meta["binding_id"], receipt.meta["reason"]) == (
        None, str(case["device"].pk), case["binding_id"], "expired")


@pytest.fixture
def kiosk_handover(monkeypatch, settings):
    settings.API_CLIENT_AUTH_REQUIRED = False
    promote = Mock(return_value=EvidenceValidationResult(size=123, content_type="image/png"))
    monkeypatch.setattr("apps.evidence.storage.finalize_upload", promote)
    monkeypatch.setattr("apps.hardware_requests.self_checkout_contact.presigned_upload",
                        lambda *a, **kw: {"url": "https://storage.test/upload", "fields": {}})
    case = kiosk("rule-v-kiosk-handover")
    opened = start(case)
    assert (opened.status_code, opened.data.get("code"), opened.data["allowed"]) == (201, None, True)
    return case, opened.data["session_id"], promote


def test_kiosk_replays_issue_and_return_without_reusing_evidence(kiosk_handover):
    case, sid, promote = kiosk_handover
    qr = case["qr"].payload
    issue = {"qr_payload": qr, "evidence_id": upload(case, sid, "issue")}
    issued = step(case, sid, "issue", issue)
    assert (issued.status_code, issued.data.get("code"), issued.data["status"]) == (201, None, "checked_out")
    returned_body = {"qr_payload": qr, "evidence_id": upload(case, sid, "return"), "remark": "All present."}
    returned = step(case, sid, "return", returned_body)
    assert (returned.status_code, returned.data.get("code"), returned.data["status"]) == (200, None, "returned")
    calls = promote.call_count
    for action, body, first in (("issue", issue, issued), ("return", returned_body, returned)):
        before = effects(signed=True)
        replay = step(case, sid, action, body)
        assert (replay.status_code, replay.data.get("code"), replay.data) == (first.status_code, None, first.data)
        unchanged(before, signed=True)
        before = effects(signed=True)
        changed = step(case, sid, action, {**body, "qr_payload": "different-qr"})
        assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")
        unchanged(before, signed=True)
    before = effects(signed=True)
    changed = step(case, sid, "return", {**returned_body, "remark": "Something changed."})
    assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")
    assert promote.call_count == calls
    unchanged(before, signed=True)
    assert AuditLog.objects.filter(makerspace=case["space"], action="devices.adapter_kiosk_handover").count() == 2

    cache.delete(f"adapter-kiosk:{sid}")
    expired = step(case, sid, "issue", issue)
    assert (expired.status_code, expired.data.get("code")) == (404, "not_found")


def test_kiosk_blank_trimmed_remark_refuses_before_photo_promotion(kiosk_handover):
    case, sid, promote = kiosk_handover
    qr = case["qr"].payload
    issued = step(case, sid, "issue", {"qr_payload": qr, "evidence_id": upload(case, sid, "issue")})
    assert (issued.status_code, issued.data.get("code")) == (201, None)
    evidence_id = upload(case, sid, "return")
    promote.reset_mock()
    before = effects(signed=True)
    refused = step(case, sid, "return", {"qr_payload": qr, "evidence_id": evidence_id, "remark": " \t "})
    assert (refused.status_code, refused.data.get("code")) == (400, "checkout_refused")
    promote.assert_not_called()
    assert not EvidenceUploadFinalization.objects.filter(evidence_id=evidence_id).exists()
    assert EvidencePhoto.objects.get(pk=evidence_id).consumption_state == EvidencePhoto.ConsumptionState.UNCONSUMED
    unchanged(before, signed=True)


@pytest.mark.parametrize("change,refusal", [("membership", (403, "membership_required")), ("access", (404, "not_found"))])
def test_kiosk_issue_replay_refuses_a_borrower_who_can_no_longer_issue(kiosk_handover, change, refusal):
    case, sid, promote = kiosk_handover
    issue = {"qr_payload": case["qr"].payload, "evidence_id": upload(case, sid, "issue")}
    fresh = {**issue, "evidence_id": upload(case, sid, "issue")}
    issued = step(case, sid, "issue", issue)
    assert (issued.status_code, issued.data.get("code")) == (201, None)
    assert issued.data["public_token"]
    member, space = case["member"], case["space"]
    if change == "membership":
        assert MakerspaceMembership.objects.filter(user=member, makerspace=space).update(status="revoked") == 1
    else:
        member.access_status = member.AccessStatus.RESTRICTED
        member.save(update_fields=["access_status"])
    promote.reset_mock()
    replies = []
    for body in (issue, {**issue, "qr_payload": "different-qr"}, fresh):
        before = effects(signed=True)
        response = step(case, sid, "issue", body)
        assert (response.status_code, response.data.get("code")) == refusal
        assert "public_token" not in response.data
        unchanged(before, signed=True)
        replies.append(response.content)
    assert replies[0] == replies[1] == replies[2]
    promote.assert_not_called()


def test_kiosk_issue_replay_rechecks_the_original_product_policy(kiosk_handover):
    case, sid, promote = kiosk_handover
    issue = {"qr_payload": case["qr"].payload, "evidence_id": upload(case, sid, "issue")}
    issued = step(case, sid, "issue", issue)
    assert (issued.status_code, issued.data.get("code")) == (201, None)
    EligibilityPolicy.objects.create(makerspace=case["space"], area="loan", item_key=f"product:{case['product'].pk}",
                                     rule={"audience": "invite"})
    promote.reset_mock()
    before = effects(signed=True)
    refused = step(case, sid, "issue", issue)
    assert (refused.status_code, refused.data.get("code")) == (403, "invite_required")
    assert "public_token" not in refused.data
    promote.assert_not_called()
    unchanged(before, signed=True)


def test_kiosk_end_rejects_a_body_with_unstorable_text_and_keeps_the_session():
    case = kiosk("kiosk-end-body")
    opened = start(case)
    assert (opened.status_code, opened.data.get("code")) == (201, None)
    sid = opened.data["session_id"]
    before = effects(signed=True)
    refused = call(case, "devices:device-adapter-kiosk-end", [sid], {"extra": ["bad\x00"]}, method="DELETE")
    assert (refused.status_code, refused.data.get("code")) == (400, "invalid_payload")
    unchanged(before, signed=True)
    assert cache.get(f"adapter-kiosk:{sid}") is not None
    ended = call(case, "devices:device-adapter-kiosk-end", [sid], method="DELETE")
    assert (ended.status_code, ended.data) == (200, {"ended": True})
    assert cache.get(f"adapter-kiosk:{sid}") is None


def test_acknowledged_dispatch_binding_can_fetch_job_files_without_extra_capability():
    case = dispatched("job-files-dispatch-only")
    AdapterBinding.objects.filter(pk=case["binding_id"]).update(capabilities=["job.dispatch"])
    job = lease_and_ack(case)
    response = case["sim"].get(f"jobs/{job['job_id']}/file")
    assert (response.status_code, response.data) == (200, {"job_id": job["job_id"], "files": []})


@pytest.mark.parametrize("camera", ["media.snapshot", "media.stream"])
def test_active_single_capability_watch_allows_signaling_and_frames(camera):
    case = adapter_case("watch-camera-only", caps=("status", camera))
    opened = case["client"].post(reverse("devices:admin-adapter-watch-create", args=[case["binding_id"]]),
                                 {"reason": "check"}, format="json")
    assert (opened.status_code, opened.data.get("code")) == (201, None)
    path = f"media/{opened.data['id']}"
    polled = case["sim"].get(f"{path}/signal")
    assert (polled.status_code, polled.data.get("code"), polled.data["signals"]) == (200, None, [])
    sent = case["sim"].post(f"{path}/signal", {"kind": "answer", "sdp": "v=0"})
    assert (sent.status_code, sent.data) == (201, {"n": 1})
    frame = case["sim"].post(f"{path}/snapshot", {"content_type": "image/jpeg", "data": "QUJDRA=="})
    assert (frame.status_code, frame.data) == (201, {"stored": True})
