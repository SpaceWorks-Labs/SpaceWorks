"""Live printer bindings, status, dispatch and terminal report review."""
from uuid import uuid4


INTEGRATION = "admin-machine-type-integration-list"
STATUS = "admin-machine-type-integration-status"
BINDING = "admin-printer-binding-list"
JOBS = "admin-printer-job-list"
APPLY = "admin-printer-job-apply"
CASES = {(name, method) for name in (INTEGRATION, BINDING, JOBS) for method in ("GET", "POST")} | {
    (STATUS, "GET"), (APPLY, "POST"),
}


def integration_control(name, method, world, enroll):
    # 1290 sweep: use the built-in printer type for the printer_agent kind and a live reporting agent for status; backend/apps/devices/services_integration_bindings.py:41-57,84-95 and services_integration_status.py:30-56
    from django.utils import timezone
    from apps.devices.models import Device
    from apps.devices.principal import DevicePrincipal
    from apps.devices.protocol import INTEGRATION_SCHEMA_VERSION
    from apps.devices.serializers_integrations import StatusSnapshotSerializer
    from apps.devices.services_integration_bindings import create_integration
    from apps.devices.services_integration_status import store_snapshot
    from apps.devices.services_printer_bindings import create_binding
    from apps.machines.models import Machine, MachineType
    from apps.machines.printer_capabilities import PRINTER_CONFIG, PRINTER_SLUG, resolve_global_printer_type

    kind = resolve_global_printer_type() or MachineType.objects.create(
        slug=PRINTER_SLUG, name="3D printer", is_builtin=True, capability_config=PRINTER_CONFIG)
    bindings = {"type_id": kind.pk}
    body = {"kind": "printer_agent", "enabled": False, "config_schema_version": 1}
    if method == "POST":
        return bindings, body, kind
    row = create_integration(world.actor, world.space.pk, kind, **{**body, "enabled": name == STATUS})
    if name == INTEGRATION:
        return bindings, None, row
    device = enroll(world, Device.Kind.PRINTER)
    machine = Machine.objects.create(makerspace=world.space, machine_type=kind, name="D07 reporting printer",
                                     type_payload={"model": "D07 sample printer"})
    create_binding(world.actor, world.space.pk, device_id=device.pk, machine_id=machine.pk)
    serializer = StatusSnapshotSerializer(data={
        "schema_version": INTEGRATION_SCHEMA_VERSION, "observed_at": int(timezone.now().timestamp()),
        "state": "printing", "progress_percent": 42,
    })
    serializer.is_valid(raise_exception=True)
    assert store_snapshot(DevicePrincipal.from_device(device), serializer.validated_data) == "stored"
    return bindings, None, (device, machine)


def control(case, world, enroll):
    from apps.devices.models import Device
    from apps.devices.principal import DevicePrincipal
    from apps.devices.services_commands import acknowledge, lease_command
    from apps.devices.services_printer_bindings import create_binding
    from apps.devices.services_printer_jobs import create_job
    from apps.devices.services_printer_reports import claim_result
    from tests.census.adapters.d07_sweep_batch06_events import member
    from tests.census.adapters.d07_sweep_batch08_jobs import make_job, new_machine

    name, method = case
    if name in {INTEGRATION, STATUS}:
        return integration_control(name, method, world, enroll)
    # 1290 sweep: resolve an enrolled printer and an active machine from the same tenant; backend/apps/devices/services_printer_bindings.py:17-42
    device = enroll(world, Device.Kind.PRINTER)
    machine = new_machine(world)
    binding_body = {"device_id": str(device.pk), "machine_id": machine.pk}
    if case == (BINDING, "POST"):
        return {}, binding_body, device
    binding = create_binding(world.actor, world.space.pk, **binding_body)
    if name == BINDING:
        return {}, None, binding
    # 1290 sweep: dispatch only a request actually running on the bound machine; backend/apps/devices/services_printer_jobs.py:13-47
    request = make_job(world, machine, member(world, "printer-job"), state="in_progress")
    body = {"binding_id": str(binding.pk), "service_request_id": request.pk, "external_job_id": f"d07-{uuid4()}"}
    if case == (JOBS, "POST"):
        return {}, body, binding
    job = create_job(world.actor, world.space.pk, **body)
    if name == JOBS:
        return {}, None, job
    # 1290 sweep: lease and acknowledge the real command and claim its completed report for manual review; backend/apps/devices/services_printer_reports.py:44-86 and services_printer_apply.py:23-53,101-110
    principal = DevicePrincipal.from_device(device)
    lease = lease_command(principal)
    assert lease["command_id"] == job.command_id
    acknowledge(principal, job.command_id, lease["lease_token"])
    job, claimed = claim_result(principal, job.pk, {
        "operation_id": str(uuid4()), "external_job_id": job.external_job_id, "outcome": "completed",
        "actual_minutes": 15, "consumptions": [],
    })
    assert claimed and job.state == "needs_review"
    return {"pk": job.pk}, None, job


def assert_control(case, prepared, data, witness):
    # 1290 sweep: identify the returned type, binding, device or report and check the final workflow state; backend/apps/devices/views_integrations.py:60-109 and views_printers.py:33-111
    name, method = case
    if case == (STATUS, "GET"):
        device, machine = witness
        assert [(str(row["device_id"]), row["machine_id"], row["snapshot"]["state"],
                 row["snapshot"]["progress_percent"]) for row in data] == [(str(device.pk), machine.pk, "printing", 42)]
    elif method == "GET":
        rows = data["results"] if isinstance(data, dict) else data
        assert [str(row["id"]) for row in rows] == [str(witness.pk)]
    elif name == INTEGRATION:
        assert (data["machine_type"], data["kind"], data["enabled"], data["config_schema_version"]) == (
            witness.pk, "printer_agent", False, 1)
    elif name == BINDING:
        assert (str(data["device"]), data["machine"], data["enabled"]) == (
            str(witness.pk), prepared.body["machine_id"], True)
    elif name == JOBS:
        assert (str(data["device"]), data["machine"], data["service_request"], data["state"], data["external_job_id"]) == (
            str(witness.device_id), witness.machine_id, prepared.body["service_request_id"], "awaiting",
            prepared.body["external_job_id"])
    elif name == APPLY:
        assert (str(data["id"]), data["state"], data["outcome"], data["actual_minutes"]) == (
            str(witness.pk), "applied", "completed", 15)
