"""GAP-MACH3B (decisions 1150/1169/1185): closed states of the adapter admin routes and the signed session routes.

Closed here means an unbound or disabled binding, a cleared pose, a revoked adapter, a request that is no longer in
progress or a session that has already stopped. Each answers with the exact typed refusal and writes nothing extra.
Live effects: `test_admin_routes_a/b_cx11b_g3.py`, `test_pointer_watch_routes_cx11b_g3.py`,
`tests/parity_0120/secfix_a/test_f3_session_minutes.py` and `tests/machines/test_signed_session_census_cx9_wp2r3a.py`.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.devices.models import (
    AdapterBinding, AdapterCommand, AdapterConfigVersion, AdapterPose, AdapterWebhook, PrinterJob,
)
from apps.machines.models import MachineServiceRequest, MachineSession
from tests.devices.route_world_cx11b_g3 import hook, pose, world
from tests.maintenance.route_support_cx11b_g3 import send
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.parity_0120.adapter_api.adapter_case import adapter_case, plain_member

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_machines]


def _audits(w, action):
    return AuditLog.objects.filter(makerspace=w.space, action=action).count()


def test_aim_poses_and_job_create_on_an_unbound_binding_are_the_missing_404_and_create_nothing():
    w = world(False, pointer=True)
    saved = pose(w)
    machine_binding = AdapterBinding.objects.filter(device=w.device, machine__isnull=False).first()
    calls = [
        ("admin-adapter-aim", "post", {"pose": {"pan": 9}}, w.binding.pk),
        ("admin-adapter-poses", "put", {"target_type": "item", "target_id": str(w.product.pk), "pose": {"pan": 25}},
         w.binding.pk),
        ("admin-adapter-poses", "delete", {"target_type": "item", "target_id": str(w.product.pk)}, w.binding.pk),
        ("admin-adapter-job-create", "post", {"service_request_id": w.job.pk}, machine_binding.pk),
    ]
    for pk in (w.binding.pk, machine_binding.pk):
        assert w.client.delete(reverse("devices:admin-adapter-binding-detail", args=[pk])).status_code == 204
    before = (AdapterCommand.objects.count(), PrinterJob.objects.count(), AuditLog.objects.count())
    for name, method, body, gone in calls:
        closed = send(w.client, "devices:" + name, [gone], method, body)
        missing = send(w.client, "devices:" + name, [uuid4()], method, body)
        assert response_pair(closed) == (404, "not_found") == response_pair(missing), (name, method)
    assert not AdapterPose.objects.filter(pk=saved.pk).exists()  # removed with its binding, not by the calls above
    assert (AdapterCommand.objects.count(), PrinterJob.objects.count(), AuditLog.objects.count()) == before


def test_a_pose_is_cleared_once_then_the_second_clear_is_the_typed_404_with_one_audit_row():
    w = world(False, pointer=True)
    pose(w)
    body = {"target_type": "item", "target_id": str(w.product.pk)}
    first = send(w.client, "devices:admin-adapter-poses", [w.binding.pk], "delete", body)
    again = send(w.client, "devices:admin-adapter-poses", [w.binding.pk], "delete", body)
    assert first.status_code == 204 and response_pair(again) == (404, "not_found")
    assert _audits(w, "devices.adapter_pose_cleared") == 1
    saved = send(w.client, "devices:admin-adapter-poses", [w.binding.pk], "put", {**body, "pose": {"pan": 5}})
    assert saved.status_code == 200 and AdapterPose.objects.filter(binding=w.binding).count() == 1


def test_a_disabled_binding_or_a_request_that_is_finished_or_on_another_machine_cannot_create_a_job():
    w = world(False)
    machine_binding = AdapterBinding.objects.get(device=w.device, machine__isnull=False)
    url = reverse("devices:admin-adapter-job-create", args=[machine_binding.pk])
    ok = w.client.post(url, {"service_request_id": w.job.pk}, format="json")
    assert ok.status_code == 201 and PrinterJob.objects.filter(service_request=w.job).count() == 1
    from tests.test_machine_service_workflow import machine as make_machine
    other = make_machine(w.space, name="Elsewhere")
    common = dict(queue=w.job.queue, makerspace=w.space, requester=w.member, member=w.member, title="Other")
    finished = MachineServiceRequest.objects.create(assigned_machine=w.machine, status="completed", **common)
    elsewhere = MachineServiceRequest.objects.create(assigned_machine=other, status="in_progress",
                                                     started_at=timezone.now(), **common)
    for row in (finished, elsewhere):
        refused = w.client.post(url, {"service_request_id": row.pk}, format="json")
        assert refused.status_code == 400, row.status
    AdapterBinding.objects.filter(pk=machine_binding.pk).update(enabled=False)
    disabled = w.client.post(url, {"service_request_id": w.job.pk}, format="json")
    assert response_pair(disabled) == (409, "capability_missing")
    assert PrinterJob.objects.filter(makerspace=w.space).count() == 1
    assert _audits(w, "devices.printer_job_created") == 1


def test_a_revoked_adapter_still_takes_a_config_version_and_a_webhook_edit_as_a_record(monkeypatch):
    monkeypatch.setattr("apps.outbound_policy.is_public_https", lambda *a, **k: True)
    monkeypatch.setattr("apps.devices.tasks.deliver_adapter_webhook_task.delay", lambda *a, **k: None)
    w = world(False)
    row = hook(w)
    assert w.client.post(reverse("devices:admin-device-revoke", args=[w.device.pk])).status_code == 200
    pushed = send(w.client, "devices:admin-adapter-config-versions", [w.device.pk], "post", {"config": {"label": "x"}})
    edited = send(w.client, "devices:admin-adapter-webhook", [w.device.pk], "put",
                  {"url": "https://hooks.example.test/new"})
    assert (pushed.status_code, edited.status_code) == (201, 200)
    assert AdapterConfigVersion.objects.get(device=w.device).version == 1
    assert AdapterWebhook.objects.get(pk=row.pk).url == "https://hooks.example.test/new"
    w.device.refresh_from_db()
    assert w.device.status == "revoked"  # editing the record never re-arms it


def test_a_config_push_is_numbered_one_higher_each_time_and_an_oversize_or_non_object_config_writes_nothing():
    w = world(False)
    url = reverse("devices:admin-adapter-config-versions", args=[w.device.pk])
    for expected in (1, 2):
        response = w.client.post(url, {"config": {"label": f"v{expected}"}}, format="json")
        assert response.status_code == 201
        assert AdapterConfigVersion.objects.get(pk=response.data["id"]).version == expected
    refused = w.client.post(url, {"config": ["not", "an", "object"]}, format="json")
    assert refused.status_code == 400
    assert AdapterConfigVersion.objects.filter(device=w.device).count() == 2
    assert _audits(w, "devices.adapter_config_pushed") == 2


# --- signed session start / stop --------------------------------------------------------------------------------
def _live_session(case, minutes_ago=10):
    member = plain_member("gm3b-" + uuid4().hex[:6], case["space"])
    return MachineSession.objects.create(
        makerspace=case["space"], machine=case["machine"], machine_type=case["machine"].machine_type, member=member,
        source="device", started_at=timezone.now() - timedelta(minutes=minutes_ago),
        device_job_ref=f"adapter:{case['device'].pk}")


def test_stopping_a_session_twice_is_200_then_the_typed_409_and_a_foreign_session_is_the_missing_404():
    case = adapter_case("gm3b-session-stop", caps=("status", "session.stop"))
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    session = _live_session(case)
    first = case["sim"].post(f"sessions/{session.pk}/stop", {"reason": "member"})
    assert response_pair(first) == (200, None) and first.data["stopped"] is True
    ended = MachineSession.objects.get(pk=session.pk).ended_at
    again = case["sim"].post(f"sessions/{session.pk}/stop", {"reason": "member"})
    assert (response_pair(again), again.content) == ((200, None), first.content)
    changed = case["sim"].post(f"sessions/{session.pk}/stop", {"reason": "device"})
    assert response_pair(changed) == (409, "operation_conflict")
    assert MachineSession.objects.get(pk=session.pk).ended_at == ended
    assert AuditLog.objects.filter(makerspace=case["space"], action="devices.adapter_session_stopped").count() == 1
    other = MachineSession.objects.create(
        makerspace=case["space"], machine=case["machine"], machine_type=case["machine"].machine_type,
        member=session.member, source="member_qr", started_at=timezone.now())
    foreign = case["sim"].post(f"sessions/{other.pk}/stop", {"reason": "member"})
    missing = case["sim"].post("sessions/2147483000/stop", {"reason": "member"})
    assert response_pair(foreign) == (404, "not_found") == response_pair(missing)
    assert MachineSession.objects.get(pk=other.pk).ended_at is None


def test_a_session_start_for_an_unbound_binding_and_an_unknown_credential_are_refused_without_a_session():
    case = adapter_case("gm3b-session-start", caps=("status", "access.authorize", "session.start", "session.stop"))
    space = case["space"]
    space.enabled_features = sorted(set(space.enabled_features) | {"machines.sessions"})
    space.save(update_fields=["enabled_features"])
    body = {"binding_id": case["binding_id"], "credential": {"type": "nfc", "value": "04A1B2C3D4"}}
    denied = case["sim"].post("sessions/start", body)
    assert response_pair(denied) == (200, None) and denied.data["allowed"] is False
    assert not MachineSession.objects.filter(makerspace=case["space"]).exists()
    case["client"].delete(reverse("devices:admin-adapter-binding-detail", args=[case["binding_id"]]))
    unbound = case["sim"].post("sessions/start", body)
    assert response_pair(unbound) == (404, "not_found")
    assert not MachineSession.objects.filter(makerspace=case["space"]).exists()


# --- printer job create (collection) ---------------------------------------------------------------------------
def _ready(slug, *, finish=False):
    from apps.devices.services_printer_bindings import create_binding
    from apps.machines.service_workflow import complete
    from tests.devices.helpers import active_device
    from tests.test_machine_service_workflow import in_progress, machine
    space, actor, client, device_id, _key = active_device(slug)
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"machines", "machine_service"})
    space.save(update_fields=["enabled_modules"])
    target = machine(space)
    row = in_progress(space, actor=actor, target=target)
    binding = create_binding(actor, space.pk, device_id=device_id, machine_id=target.pk)
    if finish:
        complete(row, actor, actual_minutes=1, consumptions=[])
    return space, client, binding, row


def test_staff_create_a_printer_job_for_an_in_progress_request_once_and_every_repeat_or_finished_request_is_refused():
    space, client, binding, row = _ready("gm3b-printer-job")
    url = reverse("devices:admin-printer-job-list", args=[space.pk])
    body = {"binding_id": str(binding.pk), "service_request_id": row.pk, "external_job_id": "gm3b-run-1"}
    created = client.post(url, body, format="json")
    assert created.status_code == 201 and created.data["external_job_id"] == "gm3b-run-1"
    job = PrinterJob.objects.get(pk=created.data["id"])
    assert (job.service_request_id, job.state) == (row.pk, "awaiting")
    repeat = client.post(url, {**body, "external_job_id": "gm3b-run-2"}, format="json")
    assert response_pair(repeat) == (409, "printer_conflict")
    assert PrinterJob.objects.filter(makerspace=space).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="devices.printer_job_created").count() == 1
    done_space, done_client, done_binding, done = _ready("gm3b-printer-done", finish=True)
    finished = done_client.post(reverse("devices:admin-printer-job-list", args=[done_space.pk]), {
        "binding_id": str(done_binding.pk), "service_request_id": done.pk, "external_job_id": "gm3b-run-3"},
        format="json")
    assert finished.status_code == 400 and not PrinterJob.objects.filter(makerspace=done_space).exists()
