"""Enrolled adapters with the capabilities and retained data the staff routes read."""
from datetime import timedelta
from uuid import uuid4


ARTIFACT_URL = "admin-adapter-artifact-url"
BIND = "admin-adapter-binding-create"
COMMAND = "admin-adapter-binding-command"
COMMANDS = "admin-adapter-commands"
CONFIG = "admin-adapter-config-versions"
CREDENTIALS = "admin-adapter-credentials"
DETAIL = "admin-adapter-detail"
EVENTS = "admin-adapter-events"
INDICATE = "admin-adapter-indicate"
JOB = "admin-adapter-job-create"
JOG = "admin-adapter-jog"
LIST = "admin-adapter-list"
LOG_BUNDLE = "admin-adapter-log-bundle"
POSES = "admin-adapter-poses"
POSITION = "admin-adapter-position"
USAGE = "admin-adapter-usage"
WATCH = "admin-adapter-watch-create"
SNAPSHOT = "admin-adapter-watch-snapshot"
WEBHOOK = "admin-adapter-webhook"
DELIVERIES = "admin-adapter-webhook-deliveries"
ROTATE = "admin-adapter-webhook-rotate"
WEBHOOKS = {WEBHOOK, DELIVERIES, ROTATE}
POINTERS = {INDICATE, JOG, POSES, POSITION}

CASES = {
    *((name, "GET") for name in (ARTIFACT_URL, COMMANDS, CONFIG, CREDENTIALS, DETAIL, EVENTS, LIST, POSES,
                                POSITION, USAGE, WEBHOOK, DELIVERIES)),
    *((name, "POST") for name in (BIND, COMMAND, CONFIG, CREDENTIALS, INDICATE, JOB, JOG, LOG_BUNDLE,
                                 WATCH, SNAPSHOT, ROTATE)),
    (POSES, "PUT"), (POSES, "DELETE"), (WEBHOOK, "PUT"), (WEBHOOK, "DELETE"),
}
WEBHOOK_HOST = "d07-adapter-hook.example.test"
DOWNLOAD_ORIGIN = "https://d07-storage.example.test"


def adapter_binding(name, world, enroll):
    # 1290 sweep: declare capabilities through hello and bind them to a product-supported target; backend/apps/devices/services_adapter_hello.py:28-53 and services_adapter_admin.py:19-56
    from apps.devices.models import Device
    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_adapter_admin import bind
    from apps.devices.services_adapter_hello import hello
    from tests.census.adapters.d07_sweep_batch08_jobs import new_machine

    caps = {
        ARTIFACT_URL: ("artifact.upload",), COMMAND: ("control",), COMMANDS: ("control",),
        JOB: ("job.dispatch",), LOG_BUNDLE: ("diagnostics",),
        USAGE: ("usage.log",), WATCH: ("media.snapshot",), SNAPSHOT: ("media.snapshot",),
    }
    capabilities = ("locate.calibrate", "locate.indicate") if name in POINTERS else caps.get(name, ("events",))
    device = enroll(world, Device.Kind.ADAPTER)
    principal = DevicePrincipal.from_device(device)
    hello(principal, {"protocol_version": 1, "adapter_kind": "generic",
                      "capabilities": [{"name": cap, "version": 1} for cap in capabilities]})
    if name in {ARTIFACT_URL, JOB, USAGE}:
        machine = new_machine(world)
        binding = bind(world.actor, device, target_type="machine", machine_id=machine.pk, capabilities=capabilities)
    else:
        binding = bind(world.actor, device, target_type="space", target_id="d07-local", capabilities=capabilities)
    return device, binding, principal


def event(principal, binding, event_type, data):
    # 1290 sweep: ingest a schema-valid, fresh event linked to the selected binding; backend/apps/devices/services_adapter_status.py:96-143
    from django.utils import timezone
    from apps.devices.models import AdapterEvent
    from apps.devices.services_adapter_status import ingest_events

    operation_id = str(uuid4())
    item = {"operation_id": operation_id, "binding_id": str(binding.pk), "type": event_type,
            "observed_at": int(timezone.now().timestamp()), "data": data}
    assert ingest_events(principal, {"events": [item]}) == {"results": [{"operation_id": operation_id, "result": "stored"}]}
    return AdapterEvent.objects.get(device_id=principal.device_id, operation_id=operation_id)


def pointer_control(name, method, world, binding, principal):
    # 1290 sweep: retain a local item pose and fresh position using a bounded LED segment; backend/apps/devices/services_adapter_locate.py:47-93,102-127
    from apps.devices.services_adapter_locate import save_pose
    from tests.return_helpers import make_product

    bindings = {"pk": binding.pk}
    led_pose = {"kind": "led_segment", "strip": 0, "start": 0, "count": 1}
    if name == POSITION:
        row = event(principal, binding, "calibration.position", {"session_id": str(uuid4()), "pose": led_pose})
        return bindings, None, row
    if name == JOG:
        return bindings, {"dx": 1, "dy": 0}, binding
    product = make_product(world.space, name="D07 pointer item")
    target = {"target_type": "item", "target_id": str(product.pk)}
    if method == "PUT":
        return bindings, {**target, "pose": led_pose}, binding
    row = save_pose(world.actor, binding.pk, **target, pose=led_pose)
    if name == INDICATE:
        return bindings, {**target, "mode": "light", "duration_seconds": 3}, binding
    return bindings, target if method == "DELETE" else None, row


def webhook_control(name, method, world, device):
    # 1290 sweep: retain an endpoint for reads, update, disable and rotation, and queue a real delivery for its log; backend/apps/devices/services_adapter_webhook.py:75-156
    from apps.devices.services_adapter_webhook import set_webhook, wake

    row, _secret = set_webhook(world.actor, device.pk, f"https://{WEBHOOK_HOST}/initial")
    if name == DELIVERIES:
        row = wake(device, "config.changed")
        assert row is not None
    body = {"url": f"https://{WEBHOOK_HOST}/updated", "include_data": True} if method == "PUT" else None
    return {"pk": device.pk}, body, row


def retained_usage(world, binding, principal):
    # 1290 sweep: report immutable usage for this adapter's own machine binding; backend/apps/devices/services_adapter_sessions.py:112-141
    from django.utils import timezone
    from apps.devices.models import AdapterUsageLog
    from apps.devices.services_adapter_sessions import log_usage

    now = int(timezone.now().timestamp())
    operation_id = str(uuid4())
    body = {"operation_id": operation_id, "binding_id": str(binding.pk), "started_at": now - 420, "ended_at": now,
            "outcome": "completed", "active_minutes": 7, "idle_minutes": 0}
    assert log_usage(principal, body) == {"operation_id": operation_id, "result": "stored"}
    return AdapterUsageLog.objects.get(makerspace=world.space, operation_id=operation_id)


def control(case, world, enroll):
    from django.utils import timezone
    from apps.devices.models import AdapterArtifact
    from apps.devices.services_adapter_commands import enqueue
    from apps.devices.services_adapter_config import push
    from apps.devices.services_adapter_credentials import set_credential
    from apps.devices.services_adapter_watch import start_watch
    from tests.census.adapters.d07_sweep_batch06_events import member
    from tests.census.adapters.d07_sweep_batch08_jobs import make_job

    name, method = case
    if name == CREDENTIALS:
        # 1290 sweep: target an active local member with a valid nontrivial test PIN; backend/apps/devices/services_adapter_credentials.py:33-60,85-89
        person = member(world, "adapter-credential")
        body = {"user_id": person.pk, "kind": "pin", "secret": "837492", "label": "D07 member PIN"}
        if method == "GET":
            return {}, None, set_credential(world.actor, world.space.pk, **body)
        return {}, body, person
    device, binding, principal = adapter_binding(name, world, enroll)
    if name in POINTERS:
        return pointer_control(name, method, world, binding, principal)
    if name in WEBHOOKS:
        return webhook_control(name, method, world, device)
    if name == ARTIFACT_URL:
        # 1290 sweep: address a retained READY private artifact of this binding; backend/apps/devices/services_adapter_artifacts.py:216-237
        now = timezone.now()
        row = AdapterArtifact.objects.create(
            makerspace=world.space, binding=binding, operation_id=uuid4(), kind="thumbnail", content_type="image/jpeg",
            size_bytes=123, object_key=f"adapter-artifacts/{world.space.pk}/{uuid4()}.jpg",
            status=AdapterArtifact.Status.READY, completed_at=now, expires_at=now + timedelta(days=1),
        )
        return {"pk": row.pk}, None, row
    if name == LIST:
        return {}, None, (device, binding)
    if name == DETAIL:
        return {"pk": device.pk}, None, (device, binding)
    if name == BIND:
        return {"pk": device.pk}, {"target_type": "space", "target_id": "d07-added", "capabilities": ["events"]}, device
    if name in {COMMAND, COMMANDS}:
        # 1290 sweep: queue the registry's pause command or list its retained row; backend/apps/devices/services_adapter_commands.py:31-59
        body = {"capability": "control", "command": "pause", "params": {}}
        if name == COMMAND:
            return {"pk": binding.pk}, body, binding
        return {"pk": device.pk}, None, enqueue(world.actor, binding.pk, **body)
    if name == EVENTS:
        return {"pk": device.pk}, None, event(principal, binding, "adapter.note", {"message": "D07 retained event"})
    if name == CONFIG:
        # 1290 sweep: seed version one so history reads it and a push can advance it; backend/apps/devices/services_adapter_config.py:38-59
        row = push(world.actor, device.pk, {"label": "D07 retained configuration"})
        body = {"config": {"label": "D07 updated configuration"}} if method == "POST" else None
        return {"pk": device.pk}, body, row
    if name == USAGE:
        return {"pk": device.pk}, None, retained_usage(world, binding, principal)
    if name == LOG_BUNDLE:
        return {"pk": binding.pk}, None, binding
    if name == JOB:
        # 1290 sweep: dispatch the machine's real in-progress service request; backend/apps/devices/services_adapter_jobs.py:33-65
        job = make_job(world, binding.machine, member(world, "adapter-job"), state="in_progress")
        return {"pk": binding.pk}, {"service_request_id": job.pk}, job
    # 1290 sweep: watch a snapshot-capable binding and preserve a current session for a still; backend/apps/devices/services_adapter_watch.py:25-49
    if name == WATCH:
        return {"pk": binding.pk}, {"reason": "D07 staff watch"}, binding
    assert name == SNAPSHOT
    row = start_watch(world.actor, binding.pk, "D07 staff snapshot")
    return {"pk": row.pk}, None, row


def assert_control(case, prepared, data, witness):
    # 1290 sweep: pair the declared result with its known adapter, binding, report or command; backend/apps/devices/views_adapter_admin.py:39-120 and views_adapter_admin_more.py:34-168
    name, method = case
    if name in {DETAIL, LIST}:
        device, binding = witness
        rows = data["results"] if name == LIST else [data]
        assert [(str(row["id"]), row["status"], [str(b["id"]) for b in row["bindings"]]) for row in rows] == [
            (str(device.pk), "active", [str(binding.pk)])]
    elif name in {COMMANDS, EVENTS, USAGE, DELIVERIES} or method == "GET" and name in {CONFIG, CREDENTIALS, POSES}:
        rows = data["results"] if isinstance(data, dict) else data
        assert [str(row["id"]) for row in rows] == [str(witness.pk)]
    elif name == BIND:
        assert (str(data["device"]), data["target_type"], data["target_id"], data["capabilities"]) == (
            str(witness.pk), "space", prepared.body["target_id"], prepared.body["capabilities"])
    elif name in {COMMAND, INDICATE, JOG, SNAPSHOT}:
        capability, command = {COMMAND: ("control", "pause"), INDICATE: ("locate.indicate", "indicate"),
                               JOG: ("locate.calibrate", "jog"), SNAPSHOT: ("media.snapshot", "snapshot")}[name]
        binding_id = witness.binding_id if name == SNAPSHOT else witness.pk
        assert (str(data["binding"]), data["capability"], data["command"], data["status"]) == (
            str(binding_id), capability, command, "queued")
    elif name == CONFIG:
        assert (data["version"], data["config"]) == (witness.version + 1, prepared.body["config"])
    elif name == CREDENTIALS:
        assert (data["user"], data["kind"], data["label"]) == (witness.pk, "pin", prepared.body["label"])
        assert {"secret", "digest"}.isdisjoint(data)
    elif name == ARTIFACT_URL:
        assert data == {"url": f"{DOWNLOAD_ORIGIN}/{witness.object_key}", "kind": witness.kind,
                        "content_type": witness.content_type}
    elif name == POSITION:
        assert data == {"pose": witness.data["pose"]}
    elif name == POSES and method == "PUT":
        assert (str(data["binding"]), data["target_type"], data["target_id"], data["pose"]) == (
            str(witness.pk), prepared.body["target_type"], prepared.body["target_id"], prepared.body["pose"])
    elif name == WATCH:
        assert (str(data["binding"]), data["status"], data["record"]) == (str(witness.pk), "active", False)
    elif name == JOB:
        assert data["state"] == "awaiting" and data["job_id"]
    elif name == LOG_BUNDLE:
        assert data["status"] == "queued" and data["command_id"]
    elif name in {WEBHOOK, ROTATE} and method != "DELETE":
        url = prepared.body["url"] if method == "PUT" else witness.url
        assert (data["url"], data["enabled"], data["include_data"], data["secret_version"]) == (
            url, True, method == "PUT", witness.secret_version + (name == ROTATE))
        assert ("secret" in data) is (name == ROTATE)
