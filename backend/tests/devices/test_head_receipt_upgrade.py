"""Signed retry behavior with rows shaped by the pre-upgrade writers."""
import hashlib
import json
from datetime import datetime, timedelta, timezone as dt_timezone
from uuid import uuid4

import pytest
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.devices import protocol, services_printer_reports
from apps.devices.models import (
    AdapterAccessLog, AdapterArtifact, AdapterBinding, AdapterCommand, AdapterConfigVersion, AdapterEvent, AdapterUsageLog,
    AdapterStatus, AdapterWatch, Device, DeviceCommand, DeviceRequestNonce, LabelPrintResult, PrinterJob,
    PrinterStatusSnapshot,
)
from apps.devices.principal import DevicePrincipal
from apps.devices.serializers_commands import CommandAckSerializer
from apps.devices.serializers_labels import LabelReceiptSerializer, RESULT_MESSAGES
from apps.devices.serializers_printers import JobSerializer
from apps.devices.services_adapter_admin import bind, unbind
from apps.devices.services_adapter_core import audit_adapter
from apps.devices.services_commands import lease_command
from apps.devices.services_printer_events import record as printer_event
from apps.machines.models_consumable_profiles import MachineTypeConsumable
from apps.machines.sessions_service import stop as stop_session
from tests.census.effects_census_D02 import effects, unchanged
from tests.census.test_adapter_acks_census_D02 import _live_adapter_session, _offline
from tests.devices.helpers import create_device, device_space, enroll, heartbeat, signed_headers, staff_client
from tests.devices.helpers_labels import label_case, signed_call
from tests.devices.printer_helpers import printer_case, result_payload, signed_post
from tests.devices.sim_agent import integrated_case, snapshot, started_request
from tests.parity_0120.adapter_api.adapter_case import SimAdapter, adapter_case, enable
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched, lease_and_ack
from tests.parity_0120.adapter_api.test_kiosk_checkout import kiosk, start, step, upload

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices]


def _expect(case, path, body, status, code=None, *, expected=None):
    before = effects(signed=True)
    reply = case["sim"].post(path, body)
    assert (reply.status_code, reply.data.get("code")) == (status, code)
    if expected is not None:
        assert reply.data == expected
    unchanged(before, signed=True)


def test_head_transport_nonce_still_refuses_replay():
    case = printer_case("head-transport-nonce")
    device = case["device"]
    nonce = protocol.b64url_encode(uuid4().bytes)
    now = timezone.now()
    DeviceRequestNonce.objects.create(
        device=device, key_version=device.key_version, nonce_digest=protocol.sha256_hex(nonce.encode("ascii")),
        claimed_at=now, expires_at=now + timedelta(seconds=settings.DEVICE_NONCE_TTL_SECONDS))
    before = effects()
    reply = heartbeat(signed_headers(device.pk, device.key_version, case["private"], nonce=nonce))
    assert (reply.status_code, reply.data.get("code")) == (401, "authentication_failed")
    unchanged(before)


def test_head_printer_snapshot_keeps_its_stale_result():
    case = integrated_case("head-printer-snapshot")
    payload = snapshot(temperatures={}, spools=[])
    row = PrinterStatusSnapshot.objects.create(
        device=case["device"], makerspace=case["space"], schema_version=payload["schema_version"],
        observed_at=datetime.fromtimestamp(payload["observed_at"], tz=dt_timezone.utc),
        received_at=timezone.now(), state=payload["state"], progress_percent=payload["progress_percent"],
        layer_current=payload["layer_current"], layer_total=payload["layer_total"], clear_token=payload["clear_token"],
        spools=[])
    retained = PrinterStatusSnapshot.objects.values().get(pk=row.pk)
    reply = case["agent"].heartbeat(payload)
    assert (reply.status_code, reply.data.get("code"), reply.data["status_snapshot"]) == (200, None, "stale")
    assert PrinterStatusSnapshot.objects.values().get(pk=row.pk) == retained


def test_head_adapter_status_row_keeps_its_stale_result():
    case = adapter_case("head-adapter-status")
    observed = int(timezone.now().timestamp())
    row = AdapterStatus.objects.create(
        binding_id=case["binding_id"], makerspace=case["space"], state="running", payload={},
        observed_at=datetime.fromtimestamp(observed, tz=dt_timezone.utc), received_at=timezone.now())
    retained = AdapterStatus.objects.values().get(pk=row.pk)
    reply = case["sim"].post("status", {"items": [
        {"binding_id": case["binding_id"], "state": "running", "observed_at": observed},
    ]})
    assert (reply.status_code, reply.data.get("code"), reply.data["results"]) == (200, None, [
        {"binding_id": case["binding_id"], "result": "stale"},
    ])
    assert AdapterStatus.objects.values().get(pk=row.pk) == retained


@pytest.mark.parametrize("kind", ["printer", "label", "adapter-job"])
def test_head_generic_command_receipt_preserves_the_lease_proof(kind):
    if kind == "adapter-job":
        case = dispatched("head-dispatched-ack")
        job = PrinterJob.objects.get(pk=case["job_id"])
        principal = DevicePrincipal.from_device(case["device"])
        lease = lease_command(principal, kinds=("adapter_job",))
        command_id = job.command_id
        job.external_job_id = "head-vendor"
        job.save(update_fields=["external_job_id"])
    elif kind == "label":
        case = label_case("head-label-ack", sent=True)
        lease = lease_command(case["principal"])
        command_id = case["label"].command_id
    else:
        case = printer_case("head-printer-ack")
        lease = lease_command(case["principal"])
        command_id = case["job"].command_id
    assert lease["command_id"] == command_id
    command = DeviceCommand.objects.get(pk=command_id)
    command.status, command.acknowledged_at = "acknowledged", timezone.now()
    command.save(update_fields=["status", "acknowledged_at", "updated_at"])
    printer_event(case["space"], case["device"], "command_acknowledged", command=command,
                  job=job if kind == "adapter-job" else case.get("job"), label=case.get("label"))
    body = {"lease_token": lease["lease_token"]}
    if kind == "adapter-job":
        _expect(case, f"jobs/{job.pk}/ack", {**body, "external_job_id": job.external_job_id},
                200, expected={"job_id": str(job.pk), "status": "acknowledged"})
        return
    before = effects(signed=True)
    if kind == "label":
        reply = signed_call(case, "devices:device-command-ack", pk=command_id, body=body)
    else:
        reply = signed_post(case, reverse("devices:device-command-ack", args=[command_id]), body)
    assert (reply.status_code, reply.data) == (200, CommandAckSerializer(command).data)
    unchanged(before, signed=True)


def test_head_adapter_command_receipt_recovers_without_the_discarded_lease_digest():
    case = adapter_case("head-adapter-command")
    token = "a" * 40
    command = AdapterCommand.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=case["binding_id"],
        device_key_version=case["device"].key_version, capability="control", command="pause", status="succeeded",
        result_code="ok", expires_at=timezone.now() + timedelta(minutes=5))
    command.completed_at = timezone.now()
    command.save(update_fields=["completed_at"])
    audit_adapter(case["space"], case["device"], "devices.adapter_command_acked", meta={
        "binding_id": str(command.binding_id), "command_id": str(command.pk), "capability": command.capability,
        "command": command.command, "outcome": command.status,
    })
    body = {"lease_token": token, "outcome": "succeeded", "result_code": "ok"}
    path = f"commands/{command.pk}/ack"
    _expect(case, path, body, 200, expected={"command_id": str(command.pk), "status": "succeeded"})
    _expect(case, path, {**body, "result_code": "offline"}, 409, "operation_conflict")


def test_head_label_result_replays_its_stored_command_status_and_outcome():
    case = label_case("head-label-result", acknowledged=True)
    label, now = case["label"], timezone.now()
    label.result, label.result_code, label.completed_at = "succeeded", "ok", now
    label.result_message = RESULT_MESSAGES["ok"]
    label.save(update_fields=["result", "result_code", "result_message", "completed_at"])
    legacy = LabelPrintResult.objects.create(
        makerspace=case["space"], label_command=label, operation_id=uuid4(), outcome="succeeded", result_code="ok",
        response_result="succeeded", response_command_status="acknowledged", response_completed_at=now)
    before = effects(signed=True)
    body = {"operation_id": str(legacy.operation_id), "outcome": "succeeded", "result_code": "ok"}
    reply = signed_call(case, "devices:device-label-command-result", body=body)
    assert (reply.status_code, reply.data.get("code"), reply.data) == (200, None, LabelReceiptSerializer(legacy).data)
    unchanged(before, signed=True)


def _head_printer_claim(monkeypatch, case, job, payload):
    # Reuse the immutable claim writer with the exact HEAD audit shape.
    def head_event(*args, binding_scope=None, **kwargs):
        return printer_event(*args, **kwargs)

    monkeypatch.setattr(services_printer_reports, "record", head_event)
    claimed, fresh = services_printer_reports.claim_result(DevicePrincipal.from_device(case["device"]), job.pk, payload)
    assert (fresh, claimed.state) == (True, "needs_review")
    return claimed


def test_head_direct_printer_claim_replays_without_a_response_snapshot(monkeypatch):
    case = printer_case("head-printer-result", leased=True)
    payload = result_payload(case)
    job = _head_printer_claim(monkeypatch, case, case["job"], payload)
    before = effects(signed=True)
    response = signed_post(case, reverse("devices:device-printer-job-result", args=[job.pk]), payload)
    assert (response.status_code, response.data.get("code"), response.data) == (200, None, JobSerializer(job).data)
    unchanged(before, signed=True)


def test_head_integration_start_and_terminal_replay_the_legacy_audit(monkeypatch):
    case = integrated_case("head-integration-result")
    row = started_request(case)
    start = {"event": "started", "external_job_id": "head-run"}
    command = DeviceCommand.objects.create(
        makerspace=case["space"], device=case["device"], device_key_version=case["device"].key_version,
        status="acknowledged", acknowledged_at=timezone.now())
    job = PrinterJob.objects.create(
        command=command, makerspace=case["space"], device=case["device"], machine=case["machine"], service_request=row,
        machine_id_snapshot=case["machine"].pk, machine_name=case["machine"].name, service_request_id_snapshot=row.pk,
        service_request_name=f"Request {row.pk}", external_job_id=start["external_job_id"],
        telemetry_state="running", progress_percent=25, telemetry_at=timezone.now())
    printer_event(case["space"], case["device"], "printer_job_created", job=job, outcome="agent_started")

    def head_ack(event):
        record(None, "machine_service.agent_report_applied", makerspace=case["space"], target=job, meta={
            "device_id": str(case["device"].pk), "service_request_id": row.pk, "event": event,
            "printer_job_id": str(job.pk), "job_state": job.state,
        })

    head_ack("started")
    before = effects(signed=True)
    response = case["agent"].report(row.pk, **start)
    assert (response.status_code, response.data.get("code"), response.data) == (200, None, JobSerializer(job).data)
    unchanged(before, signed=True)
    job.progress_percent, job.telemetry_at = 50, timezone.now() + timedelta(microseconds=1)
    job.save(update_fields=["progress_percent", "telemetry_at"])
    before = effects(signed=True)
    reply = case["agent"].report(row.pk, **start)
    assert (reply.status_code, reply.data.get("code"), reply.data) == (200, None, {
        **JobSerializer(job).data, "telemetry_state": "", "telemetry_at": None, "progress_percent": None,
    })
    unchanged(before, signed=True)
    payload = {"external_job_id": job.external_job_id, "outcome": "completed", "operation_id": str(uuid4()),
               "actual_minutes": 12, "consumptions": []}
    job = _head_printer_claim(monkeypatch, case, job, payload)
    head_ack("completed")
    terminal = {**payload, "event": "completed"}
    terminal.pop("outcome")
    before = effects(signed=True)
    response = case["agent"].report(row.pk, **terminal)
    assert (response.status_code, response.data.get("code"), response.data) == (200, None, JobSerializer(job).data)
    unchanged(before, signed=True)


@pytest.mark.parametrize("rejected_first", [False, True])
def test_head_adapter_report_reuses_retained_profile_actuals(monkeypatch, rejected_first):
    from apps.machines.consumable_usage import record_actuals

    case = dispatched("head-adapter-result")
    leased = lease_and_ack(case)
    job = PrinterJob.objects.get(pk=leased["job_id"])
    definition = MachineTypeConsumable.objects.create(
        makerspace=case["space"], machine_type=case["machine"].machine_type, key="sheet", name="Sheet",
        unit="sheet", record_by=["adapter"])
    entries = [{"key": definition.key, "quantity": 2}]
    record_actuals(case["request"], None, entries, source="adapter", device_ref=str(case["device"].pk))
    payload = {"operation_id": str(uuid4()), "outcome": "completed", "actual_minutes": 12, "consumptions": []}
    if rejected_first:
        # HEAD committed the profile rows before attempting this printer claim.
        with pytest.raises(ValidationError) as rejected:
            services_printer_reports.claim_result(DevicePrincipal.from_device(case["device"]), job.pk, {
                **payload, "external_job_id": job.external_job_id, "actual_grams": 1,
            })
        assert (rejected.value.status_code, rejected.value.get_codes()) == (400, ["invalid"])
    _head_printer_claim(monkeypatch, case, job, {**payload, "external_job_id": job.external_job_id})
    path = f"jobs/{job.pk}/report"
    successful_body = payload if rejected_first else {**payload, "profile_consumptions": entries}
    _expect(case, path, successful_body, 200, expected={
        "job_id": str(job.pk), "state": "needs_review", "operation_id": payload["operation_id"],
    })
    _expect(case, path, {**payload, "profile_consumptions": [{"key": definition.key, "quantity": 3}]},
            409, "printer_conflict")


def _adapter_without_bindings():
    space = device_space("head-event-never")
    enable(space)
    manager, client = staff_client(space, "head-event-never-manager")
    created = create_device(client, space, kind="adapter")
    enrolled, private, _ = enroll(created["enrollment"])
    assert (enrolled.status_code, enrolled.data.get("code")) == (200, None)
    device = Device.objects.get(pk=created["device"]["id"])
    sim = SimAdapter(device, private)
    hello = sim.hello(["status", "events"])
    assert (hello.status_code, hello.data.get("code")) == (200, None)
    return {"space": space, "device": device, "sim": sim, "manager": manager}


@pytest.mark.parametrize("binding_history", ["never", "unbound", "later", "deleted", "current", "retained", "mixed"])
def test_head_event_receipt_requires_proof_of_the_original_binding(binding_history):
    case = _adapter_without_bindings() if binding_history == "never" else adapter_case("head-event-" + binding_history)
    device, space = case["device"], case["space"]
    binding = AdapterBinding.objects.filter(device=device, makerspace=space).first()
    if binding_history == "unbound":
        unbind(case["manager"], binding)
    if binding_history == "mixed":
        AdapterBinding.objects.create(makerspace=space, device=device, target_type="space",
                                      target_id=str(space.pk), capabilities=["events"])
    received = binding.created_at - timedelta(microseconds=1) if binding_history == "later" else timezone.now()
    observed = int(received.timestamp())
    bound = binding_history in ("deleted", "current", "mixed")
    body = {"operation_id": str(uuid4()), "type": "adapter.note", "observed_at": observed,
            "data": {"message": "Legacy note"}}
    AdapterEvent.objects.create(
        makerspace=space, device=device, binding=binding if bound else None, operation_id=body["operation_id"],
        event_type=body["type"], capability="events", data=body["data"], received_at=received,
        observed_at=datetime.fromtimestamp(observed, tz=dt_timezone.utc))
    if binding_history in ("deleted", "mixed"):
        unbind(case["manager"], binding)
        _expect(case, "events", {"events": [body]}, 404, "not_found")
    else:
        if binding_history == "current":
            body["binding_id"] = str(binding.pk)
        _expect(case, "events", {"events": [body]}, 200, expected={
            "results": [{"operation_id": body["operation_id"], "result": "duplicate"}],
        })


@pytest.mark.parametrize("target_type,capability", [
    ("door", "access.authorize"),
    ("machine", "access.authorize"),
    ("machine", "job.dispatch"),
])
def test_head_job_event_replay_checks_removed_binding_capability(target_type, capability):
    was_bound = capability == "job.dispatch"
    case = adapter_case("head-job-event", caps=("status", capability),
                        extra=() if was_bound else ("job.dispatch",))
    device, space, manager = case["device"], case["space"], case["manager"]
    if target_type == "door":
        binding = bind(manager, device, target_type=target_type, capabilities=(capability,))
    else:
        binding = AdapterBinding.objects.get(pk=case["binding_id"])
    received = timezone.now()
    observed = int(received.timestamp())
    body = {"operation_id": str(uuid4()), "type": "job.needs_attention", "observed_at": observed,
            "data": {"job_id": str(uuid4()), "reason": "paused"}}
    AdapterEvent.objects.create(
        makerspace=space, device=device, binding=binding if was_bound else None, operation_id=body["operation_id"],
        event_type=body["type"], capability="job.dispatch", data=body["data"], received_at=received,
        observed_at=datetime.fromtimestamp(observed, tz=dt_timezone.utc))
    unbind(manager, binding)
    if was_bound:
        _expect(case, "events", {"events": [body]}, 404, "not_found")
    else:
        _expect(case, "events", {"events": [body]}, 200, expected={
            "results": [{"operation_id": body["operation_id"], "result": "duplicate"}],
        })


def test_head_usage_receipt_ignores_the_unstored_stop_reason():
    case = adapter_case("head-usage")
    end = int(timezone.now().timestamp())
    body = {"binding_id": case["binding_id"], "operation_id": str(uuid4()), "started_at": end - 600, "ended_at": end,
            "active_minutes": 10, "idle_minutes": 0, "outcome": "stopped", "stop_reason": "offline"}
    row = AdapterUsageLog.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=case["binding_id"],
        operation_id=body["operation_id"], started_at=datetime.fromtimestamp(end - 600, tz=dt_timezone.utc),
        ended_at=datetime.fromtimestamp(end, tz=dt_timezone.utc), active_minutes=10, idle_minutes=0, outcome="stopped",
        error_code="", consumptions=[])
    audit_adapter(case["space"], case["device"], "devices.adapter_usage_logged", meta={
        "binding_id": case["binding_id"], "usage_id": str(row.pk), "outcome": "stopped",
    })
    _expect(case, "usage", body, 200, expected={"operation_id": body["operation_id"], "result": "duplicate"})
    _expect(case, "usage", {**body, "active_minutes": 11}, 409, "operation_conflict")


def test_head_offline_receipt_reuses_the_wire_intent_digest():
    case, item = _offline()
    now = timezone.now()
    intent = {key: value for key, value in item.items() if key != "operation_id"}
    AdapterAccessLog.objects.create(
        makerspace=case["space"], device=case["device"], binding_id=item["binding_id"], credential_type="nfc",
        allowed=item["allowed"], reason=item["reason"], offline=True, operation_id=item["operation_id"],
        intent_sha256=hashlib.sha256(json.dumps(intent, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        created_at=datetime.fromtimestamp(item["decided_at"], tz=dt_timezone.utc))
    audit_adapter(case["space"], case["device"], "devices.adapter_offline_decisions_reconciled", meta={
        "count": 1, "received_at": int(now.timestamp()), "operation_ids": [item["operation_id"]],
    })
    _expect(case, "access/offline-decisions", {"decisions": [item]}, 200, expected={
        "results": [{"operation_id": item["operation_id"], "result": "duplicate"}],
    })


def test_head_stopped_session_keeps_its_closed_refusal():
    case, session = _live_adapter_session()
    session = stop_session(session, actor=None, reason="member", minutes=10)
    audit_adapter(case["space"], case["device"], "devices.adapter_session_stopped", meta={
        "session_id": session.pk, "reason": "member",
    })
    _expect(case, f"sessions/{session.pk}/stop", {"reason": "member", "active_minutes": 10}, 409, "session_closed")


def test_head_config_receipt_replays_the_recorded_acknowledgement():
    case = adapter_case("head-config-ack")
    row = AdapterConfigVersion.objects.create(
        makerspace=case["space"], device=case["device"], version=7, config={"interval": 10},
        acked_at=timezone.now(), ack_outcome="applied", ack_detail="saved")
    audit_adapter(case["space"], case["device"], "devices.adapter_config_acked", meta={
        "version": row.version, "outcome": row.ack_outcome,
    })
    body = {"version": row.version, "outcome": row.ack_outcome, "detail": row.ack_detail}
    _expect(case, "config/ack", body, 200, expected={"version": row.version, "outcome": "applied"})
    _expect(case, "config/ack", {**body, "detail": "changed"}, 409, "operation_conflict")


def test_head_artifact_uses_retained_metadata_without_the_wire_capture_time():
    from apps.devices.services_adapter_artifacts import retention_days

    case = adapter_case("head-artifact", caps=("status", "artifact.upload"))
    now = timezone.now()
    body = {"binding_id": case["binding_id"], "operation_id": str(uuid4()), "kind": "thumbnail",
            "content_type": "image/jpeg", "size_bytes": 123, "captured_at": int(now.timestamp()) - 120}
    row = AdapterArtifact.objects.create(
        makerspace=case["space"], binding_id=case["binding_id"], operation_id=body["operation_id"],
        kind=body["kind"], content_type=body["content_type"], size_bytes=body["size_bytes"], status="ready",
        object_key=f"adapter-artifacts/{case['space'].pk}/{case['binding_id']}/{uuid4().hex}",
        captured_at=now, completed_at=now, expires_at=now + timedelta(days=retention_days(body["kind"])))
    for action in ("devices.adapter_artifact_requested", "devices.adapter_artifact_stored"):
        audit_adapter(case["space"], case["device"], action, meta={
            "binding_id": case["binding_id"], "artifact_id": str(row.pk), "kind": row.kind, "size_bytes": row.size_bytes,
        })
    duplicate = {"artifact_id": str(row.pk), "status": "ready", "duplicate": True}
    _expect(case, "artifacts", body, 201, expected=duplicate)
    _expect(case, "artifacts", {**body, "captured_at": body["captured_at"] - 60}, 201, expected=duplicate)
    _expect(case, "artifacts", {**body, "content_encoding": "gzip"}, 409, "operation_conflict")
    _expect(case, "artifacts", {**body, "captured_at": -1}, 409, "operation_conflict")
    _expect(case, "artifacts", {**body, "size_bytes": 124}, 409, "operation_conflict")
    _expect(case, f"artifacts/{row.pk}/complete", {}, 200, expected={"artifact_id": str(row.pk), "status": "ready"})


def test_head_recording_reservation_keeps_its_already_requested_refusal():
    case = adapter_case("head-recording", caps=("status", "media.snapshot"))
    now = timezone.now()
    watch = AdapterWatch.objects.create(
        makerspace=case["space"], binding_id=case["binding_id"], viewer=case["manager"], record=True,
        expires_at=now + timedelta(minutes=5), recording_expires_at=now + timedelta(days=7), recording_size_bytes=123)
    watch.recording_key = f"adapter-recordings/{case['space'].pk}/{watch.pk}"
    watch.save(update_fields=["recording_key"])
    record(case["manager"], "devices.adapter_watch_started", makerspace=case["space"], target=case["device"], meta={
        "watch_id": str(watch.pk), "binding_id": str(watch.binding_id), "record": True,
    })
    path = f"media/{watch.pk}/recording"
    _expect(case, path, {"content_type": "video/quicktime", "size_bytes": 123}, 400, "content_type_not_allowed")
    _expect(case, path, {"content_type": "video/webm", "size_bytes": 123}, 409, "recording_already_requested")


def test_head_kiosk_uses_the_workflow_evidence_without_a_handover_receipt(monkeypatch, settings):
    from apps.evidence.storage import EvidenceValidationResult
    from apps.hardware_requests import self_checkout_workflow

    settings.API_CLIENT_AUTH_REQUIRED = False
    monkeypatch.setattr("apps.evidence.storage.finalize_upload",
                        lambda *_: EvidenceValidationResult(size=123, content_type="image/png"))
    monkeypatch.setattr("apps.hardware_requests.self_checkout_contact.presigned_upload",
                        lambda *_, **__: {"url": "https://storage.test/upload", "fields": {}})
    case = kiosk("head-kiosk")
    opened = start(case)
    assert (opened.status_code, opened.data.get("code"), opened.data["allowed"]) == (201, None, True)
    sid = opened.data["session_id"]
    cache_key = f"adapter-kiosk:{sid}"
    cached = cache.get(cache_key)
    cached.pop("binding_generation")
    cache.set(cache_key, cached, 300)
    qr = case["qr"].payload
    issue_id = upload(case, sid, "issue")
    loan = self_checkout_workflow.checkout_tool(case["space"], case["member"], qr, evidence_id=issue_id,
                                                remark="", kit_checklist=[])
    assert loan.status == "checked_out"
    before = effects(signed=True)
    response = step(case, sid, "issue", {"qr_payload": qr, "evidence_id": issue_id})
    assert (response.status_code, response.data.get("code")) == (400, "checkout_refused")
    unchanged(before, signed=True)

    return_id = upload(case, sid, "return")
    self_checkout_workflow.return_tool(case["space"], case["member"], qr, evidence_id=return_id,
                                       remark="All present.", report_problem=False, problem_note="", kit_checklist=[])
    before = effects(signed=True)
    response = step(case, sid, "return", {"qr_payload": qr, "evidence_id": return_id, "remark": "All present."})
    assert (response.status_code, response.data.get("code")) == (400, "return_refused")
    unchanged(before, signed=True)
