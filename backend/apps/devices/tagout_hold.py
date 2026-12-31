"""A tagged-out machine is not started from the console, and the tag-out calls back what is still waiting (F8).

``refuse_tagged_out`` is the rule for the start routes and ``held_out`` the second line when an adapter fetches.
``hold_machine`` runs inside ``machines.tagout.tag_out``. All of them run under the makerspace row lock, which the
tag-out and every enqueue, lease and ack take first, so a start and a tag-out cannot both win. None of this is ever
asked on the way of a stop, pause or power off, and nothing here claims that a machine is off.
"""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.devices.models import AdapterBinding, AdapterCommand, Device, DeviceCommand, PrinterJob
from apps.devices.printer_access import lock_job_parents
from apps.devices.stop_commands import is_stop
from apps.machines.models import Machine
from apps.machines.tagout import open_tagout, require_not_tagged_out

#: The result code of a start or job that a tag-out cancelled.
TAGGED_OUT = "machine_tagged_out"

Status = AdapterCommand.Status
JOB = DeviceCommand.Status


def _machine(machine_id):
    if machine_id is None:
        return None
    return Machine.objects.select_related("makerspace").filter(pk=machine_id).first()


def refuse_tagged_out(machine_id):
    """409 ``machine_tagged_out``; only for starts."""
    machine = _machine(machine_id)
    if machine is not None:
        require_not_tagged_out(machine)


def open_since(machine_id):
    machine = _machine(machine_id)
    row = None if machine is None else open_tagout(machine)
    return None if row is None else row.started_at


def held_out(machine_id):
    return open_since(machine_id) is not None


def is_motion_start(command):
    return command.capability == "control" and not is_stop(command.capability, command.command, command.params)


def hold_machine(machine, actor):
    """Cancel every waiting start and job of the machine, and queue a stop for what an adapter already fetched.

    Returns ``stop_queued`` and ``may_still_run``. The second is true whenever something may have reached the
    machine; it says nothing about a machine started at its own buttons, so false never means "it is off".
    """
    now = timezone.now()
    owed = _owed_stops(machine)  # before cancelling, which would make a fetched start look like a failed one
    waiting = AdapterCommand.objects.select_for_update(of=("self",)).select_related("device").filter(
        makerspace_id=machine.makerspace_id, binding__machine_id=machine.pk, capability="control",
        status__in=(Status.QUEUED, Status.LEASED))
    from apps.devices.services_adapter_commands import _fail_delivery
    for start in waiting:
        if is_motion_start(start):
            _fail_delivery(start.device, start, TAGGED_OUT, now)
    job_stops, fetched_job = _hold_jobs(machine, actor)
    queued = [_queue_stop(machine, actor, now, *stop) for stop in [*owed, *job_stops]]
    return {"stop_queued": any(queued), "may_still_run": bool(owed) or fetched_job}


def _bindings(machine, capability):
    return AdapterBinding.objects.select_related("device", "status").filter(
        makerspace_id=machine.makerspace_id, machine_id=machine.pk, capabilities__contains=[capability])


def _owed_stops(machine):
    """``(binding, capability, command, params)`` for each control binding whose machine may be running."""
    owed = []
    for binding in _bindings(machine, "control"):
        stop = _stop_for(binding)
        if stop is not None:
            owed.append((binding, "control", *stop))
    return owed


def _stop_for(binding):
    rows = AdapterCommand.objects.filter(binding=binding, capability="control").order_by("-created_at", "-id")
    for row in rows.iterator(chunk_size=50):
        if is_motion_start(row):
            if row.status in (Status.LEASED, Status.SUCCEEDED) or (
                    row.attempts and row.status in (Status.QUEUED, Status.EXPIRED)):
                return ("pause", {}) if row.command == "resume" else ("power", {"on": False})
        elif row.status == Status.SUCCEEDED:
            break  # a stop was carried out after every earlier start
    status = getattr(binding, "status", None)  # what the adapter reported: maybe started at the machine itself
    if status is None:
        return None
    if status.payload.get("power") == "on":
        return "power", {"on": False}
    return ("pause", {}) if status.state == "running" else None


def _hold_jobs(machine, actor):
    """Cancel the waiting jobs; return the stops for those an adapter fetched, and whether any was fetched."""
    from apps.devices.services_commands import JOB_COMMAND_KINDS, cancel_command
    jobs = list(PrinterJob.objects.select_related("command", "device").filter(
        makerspace_id=machine.makerspace_id, machine_id=machine.pk, state=PrinterJob.State.AWAITING,
        command__kind__in=JOB_COMMAND_KINDS, command__status__in=(JOB.QUEUED, JOB.LEASED, JOB.ACKNOWLEDGED),
    ).order_by("created_at", "id"))
    stops, fetched = [], False
    for job in jobs:
        lock_job_parents(job.device, PrinterJob.objects.filter(pk=job.pk))
        command = DeviceCommand.objects.select_for_update(of=("self",)).get(pk=job.command_id)
        reached = command.status != JOB.QUEUED or command.attempts > 0
        if command.status in (JOB.QUEUED, JOB.LEASED):
            cancel_command(machine.makerspace, job.device, command, job=job, code=TAGGED_OUT, actor=actor)
        if not reached:
            continue
        fetched = True
        binding = _bindings(machine, "job.dispatch").filter(device=job.device).first()
        if binding is not None:  # the printer protocol itself has no stop
            stops.append((binding, "job.dispatch", "cancel_job", {"job_id": str(job.pk)}))
    return stops, fetched


def _queue_stop(machine, actor, now, binding, capability, command, params):
    if not binding.enabled or binding.device.status != Device.Status.ACTIVE:
        return False  # nothing would ever fetch it
    from apps.devices.services_adapter_commands import COMMAND_TTL_SECONDS, supersede_starts
    from apps.devices.services_adapter_webhook import wake
    row = AdapterCommand.objects.create(
        makerspace=machine.makerspace, device=binding.device, binding=binding,
        device_key_version=binding.device.key_version, capability=capability, command=command, params=params,
        created_by=actor, expires_at=now + timedelta(seconds=COMMAND_TTL_SECONDS))
    supersede_starts(row, now)
    audit.record(actor, "devices.adapter_command_queued", makerspace=machine.makerspace, target=binding.device, meta={
        "device_id": str(binding.device_id), "binding_id": str(binding.pk), "capability": capability,
        "command": command, "command_id": str(row.pk)})
    transaction.on_commit(lambda: wake(
        binding.device, "command.queued", binding_id=binding.pk, capability=capability, command=command), robust=True)
    return True
