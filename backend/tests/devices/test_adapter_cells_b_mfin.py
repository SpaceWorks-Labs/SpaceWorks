"""MACH-FINISH: kiosk, media, artifact, offline-decision, config-ack and session-stop cells, by URL name, exact outcomes."""
import time
import uuid
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.devices.models import AdapterAccessLog, AdapterArtifact, AdapterConfigVersion, AdapterWatch
from apps.devices.services_adapter_core import credential_digest
from apps.evidence.storage import EvidenceValidationResult
from apps.machines.models import MachineSession
from tests.devices.adapter_named_mfin import call
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member
from tests.parity_0120.adapter_api.test_kiosk_checkout import NFC, kiosk, start, step, upload
from tests.parity_0120.adapter_api.test_media_label_notify import FRAME, watching
from tests.parity_0120.adapter_media.test_history_diagnostics_cache_config import CACHE, HISTORY, _cache_case

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture(autouse=True)
def _storage(monkeypatch, settings):
    cache.clear()
    settings.API_CLIENT_AUTH_REQUIRED = False
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda evidence, max_bytes: EvidenceValidationResult(size=123, content_type="image/png"))
    monkeypatch.setattr("apps.hardware_requests.self_checkout_contact.presigned_upload",
                        lambda key, content_type, **kwargs: {"url": "https://storage.test/upload", "fields": {}})
    monkeypatch.setattr("apps.machines.service_storage.presigned_upload",
                        lambda *args, **kwargs: {"url": "https://s.test/u", "method": "PUT"})
    monkeypatch.setattr("apps.machines.service_storage.finalize_upload", lambda *args, **kwargs: 123)
    monkeypatch.setattr("apps.devices.services_adapter_recording._presign", lambda key, ct, size, ttl: {"url": "https://s.test/u", "fields": {}})


def test_kiosk_start_opens_a_session_return_needs_remark_and_photo_and_end_closes_it():
    case = kiosk("mfin-kiosk")
    sid = call(case, "devices:device-adapter-kiosk-start",
               body={"binding_id": case["kiosk_binding"], "credential": {"type": "nfc", "value": NFC}})
    assert (sid.status_code, sid.data["allowed"]) == (201, True), sid.data
    sid = sid.data["session_id"]
    qr = case["qr"].payload
    issued = step(case, sid, "issue", {"qr_payload": qr, "evidence_id": upload(case, sid, "issue")})
    assert issued.status_code == 201, issued.data
    photo = upload(case, sid, "return")
    no_remark = call(case, "devices:device-adapter-kiosk-return", [sid], {"qr_payload": qr, "evidence_id": photo})
    assert no_remark.status_code == 400, no_remark.data
    returned = call(case, "devices:device-adapter-kiosk-return", [sid], {"qr_payload": qr, "evidence_id": photo, "remark": "All present."})
    assert (returned.status_code, returned.data.get("code")) == (200, None)
    ended = call(case, "devices:device-adapter-kiosk-end", [sid], method="DELETE")
    assert (ended.status_code, ended.data) == (200, {"ended": True})
    assert step(case, sid, "scan", {"qr_payload": qr}).status_code == 404
    denied = call(case, "devices:device-adapter-kiosk-start",
                  body={"binding_id": case["kiosk_binding"], "credential": {"type": "nfc", "value": "FFFFFFFF"}})
    assert (denied.data["allowed"], "session_id" in denied.data) == (False, False)


def test_media_signal_and_snapshot_work_while_the_watch_is_open_and_refuse_once_it_ended():
    case, opened = watching("mfin-media")
    watch = opened.data["id"]
    viewer = f"/api/v1/member/adapter-watch/{watch}/signal"
    assert case["client"].post(viewer, {"kind": "offer", "sdp": "v=0"}, format="json").status_code == 201
    answer = call(case, "devices:device-adapter-media-signal", [watch], {"kind": "answer", "sdp": "v=0"})
    assert answer.status_code == 201, answer.data
    assert call(case, "devices:device-adapter-media-snapshot", [watch], FRAME).status_code == 201
    assert case["client"].get(f"/api/v1/member/adapter-watch/{watch}/frame").data["data"] == FRAME["data"]
    AdapterWatch.objects.filter(pk=watch).update(status="ended")
    late_signal = call(case, "devices:device-adapter-media-signal", [watch], {"kind": "bye"})
    late_frame = call(case, "devices:device-adapter-media-snapshot", [watch], FRAME)
    assert (late_signal.status_code, late_frame.status_code) == (409, 409)


def test_staff_snapshot_request_queues_one_command_while_open_and_is_refused_after_the_watch_ended():
    case, opened = watching("mfin-staffsnap")
    watch = opened.data["id"]
    url = f"/api/v1/admin/adapter-watches/{watch}/snapshot"
    live = case["client"].post(url, {}, format="json")
    assert live.status_code == 201, live.data
    AdapterWatch.objects.filter(pk=watch).update(status="ended")
    closed = case["client"].post(url, {}, format="json")
    assert (closed.status_code, str(closed.data["code"])) == (409, "watch_ended"), (closed.status_code, closed.data)


def test_recording_is_stored_for_an_opt_in_watch_and_refused_for_a_plain_one():
    case, plain = watching("mfin-rec")
    body = {"content_type": "video/webm", "size_bytes": 123}
    refused = call(case, "devices:device-adapter-media-recording", [plain.data["id"]], body)
    assert (refused.status_code, refused.data["code"]) == (403, "permission_denied"), refused.data
    ended = case["client"].delete(reverse("devices:admin-adapter-watch-detail", args=[plain.data["id"]]))
    assert (ended.status_code, ended.data.get("code"), ended.data["status"]) == (200, None, "ended")
    recorded = case["client"].post(reverse("devices:admin-adapter-watch-create", args=[case["binding_id"]]),
                                   {"record": True}, format="json")
    assert (recorded.status_code, recorded.data.get("code"), recorded.data["record"]) == (201, None, True)
    stored = call(case, "devices:device-adapter-media-recording", [recorded.data["id"]], body)
    assert (stored.status_code, stored.data.get("code")) == (201, None), stored.data


def test_artifact_request_stages_an_upload_for_a_thumbnail():
    case = adapter_case("mfin-art", caps=("status", "events", "artifact.upload", "detection.report"))
    body = {"operation_id": str(uuid.uuid4()), "binding_id": case["binding_id"], "kind": "thumbnail",
            "content_type": "image/jpeg", "size_bytes": 123}
    made = call(case, "devices:device-adapter-artifact-request", body=body)
    assert made.status_code == 201 and made.data["upload"]["url"].startswith("https://"), made.data
    assert AdapterArtifact.objects.get(pk=made.data["artifact_id"]).status == "pending"


def test_offline_decisions_reconcile_idempotently_and_config_ack_closes_a_version():
    case, member, _ = _cache_case("mfin-cache")
    digest = credential_digest(case["space"].pk, "nfc", "04A1B2C3D4")
    body = {"decisions": [{"operation_id": str(uuid.uuid4()), "binding_id": case["binding_id"], "digest": digest,
                           "allowed": True, "decided_at": int(time.time()) - 600}]}
    first = call(case, "devices:device-adapter-offline-decisions", body=body)
    again = call(case, "devices:device-adapter-offline-decisions", body=body)
    assert first.data["results"][0]["result"] == "stored"
    assert (first.status_code, first.data.get("code")) == (200, None)
    assert (again.status_code, again.data) == (200, {"results": [
        {"operation_id": body["decisions"][0]["operation_id"], "result": "duplicate"},
    ]})
    row = AdapterAccessLog.objects.get(offline=True)
    assert (row.allowed, row.member_id, row.credential_type) == (True, member.pk, "nfc")
    future = {"decisions": [{**body["decisions"][0], "operation_id": str(uuid.uuid4()), "decided_at": int(time.time()) + 3600}]}
    assert call(case, "devices:device-adapter-offline-decisions", body=future).status_code == 400
    pushed = case["client"].post(reverse("devices:admin-adapter-config-versions", args=[case["device"].pk]),
                                 {"config": {"poll_seconds": 30}}, format="json")
    assert pushed.status_code == 201, pushed.data
    acked = call(case, "devices:device-adapter-config-ack", body={"version": 1, "outcome": "applied"})
    assert (acked.status_code, acked.data["outcome"]) == (200, "applied"), acked.data
    assert call(case, "devices:device-adapter-config-ack", body={"version": 9, "outcome": "applied"}).status_code == 404
    assert AdapterConfigVersion.objects.get(device=case["device"]).acked_at is not None


def test_session_stop_bills_an_honest_report_as_reported_and_a_second_stop_is_a_409():
    case = adapter_case("mfin-stop", caps=("status", "session.stop"))
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    member = plain_member("mfin-stop-m", case["space"])
    session = MachineSession.objects.create(
        makerspace=case["space"], machine=case["machine"], machine_type=case["machine"].machine_type, member=member,
        source="device", started_at=timezone.now() - timedelta(minutes=30), device_job_ref=f"adapter:{case['device'].pk}")
    body = {"reason": "member", "active_minutes": 27, "idle_minutes": 2}
    stopped = call(case, "devices:device-adapter-session-stop", [session.pk], body)
    assert stopped.status_code == 200, stopped.data
    session.refresh_from_db()
    assert (stopped.data["minutes"], session.duration_minutes, session.flagged) == (29, 29, False)
    again = call(case, "devices:device-adapter-session-stop", [session.pk], body)
    assert (again.status_code, again.data.get("code"), again.content) == (200, None, stopped.content)
    changed = call(case, "devices:device-adapter-session-stop", [session.pk], {**body, "idle_minutes": 1})
    assert (changed.status_code, changed.data.get("code")) == (409, "operation_conflict")

