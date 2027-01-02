"""A tagged-out machine is not started from the console, and the tag-out calls back what is still waiting (F8).

``refuse_tagged_out`` is the rule for the start routes and ``held_out`` the second line when an adapter fetches.
``hold_machine`` runs inside ``machines.tagout.tag_out``. All of them run under the makerspace row lock, which the
tag-out and every enqueue, lease and ack take first, so a start and a tag-out cannot both win. None of this is ever
asked on the way of a stop, pause or power off, and nothing here claims that a machine is off.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.audit import services as audit
from apps.devices.command_fetch import reachable, still_fetchable
from apps.devices.models import AdapterAccessCache, AdapterBinding, AdapterCommand, Device, DeviceCommand, PrinterJob
from apps.devices.printer_access import lock_job_parents
from apps.devices.services_locks import lock_tenant
from apps.devices.stop_commands import SUPERSEDED, is_stop
from apps.machines.models import Machine, MachineDowntime
from apps.machines.tagout import KIND, open_tagout, require_not_tagged_out
from apps.operations.sweep_isolation import keep_going

#: The result code of a start or job that a tag-out cancelled.
TAGGED_OUT = "machine_tagged_out"
#: Result codes this server sets when it closes a command; a fetched start closed by one may still have been done.
CLOSED_HERE = (SUPERSEDED, TAGGED_OUT, "attempts_exhausted", "capability_switched_off", "binding_unavailable")
#: How long a called-back job without a confirmed stop still counts, and a failed clean-up is tried again.
CALLED_BACK_FOR = timedelta(days=7)
RETRY_FOR = timedelta(hours=24)
FAILED_STEP = "tagout_hold"
#: A report older than this says nothing about now; an adapter's clock may be this far off (the status route's limit).
REPORT_FRESH = timedelta(minutes=5)
CLOCK_DIFFERENCE = timedelta(seconds=300)
#: A fetched job of an adapter that has no way to cancel it.
NO_STOP = "no_stop"
logger = logging.getLogger(__name__)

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


def hold_machine(machine, actor, *, since=None):
    """Cancel every waiting start and job of the machine, and queue a stop for what an adapter already fetched.

    Control stops go first and each job has its own savepoint, so one broken job costs no other stop. Returns
    ``stop_queued`` (every target that needs one has a stop on its way), ``may_still_run`` (something fetched has no
    confirmed stop) and ``unreachable`` (an adapter that would need a stop cannot be asked). False never means "it is
    off". ``since`` (the retry of a failed clean-up) keeps a stop made since then from being repeated.
    """
    now = timezone.now()
    owed = _owed_stops(machine, now)  # before cancelling, which would make a fetched start look like a failed one
    cleared = {binding.pk for binding, *_ in owed if _note_cleared(binding, now)}  # the note only, never the stop
    waiting = AdapterCommand.objects.select_for_update(of=("self",)).select_related("device").filter(
        makerspace_id=machine.makerspace_id, binding__machine_id=machine.pk, capability="control",
        status__in=(Status.QUEUED, Status.LEASED))
    from apps.devices.services_adapter_commands import _fail_delivery
    for start in waiting:
        if is_motion_start(start):
            _fail_delivery(start.device, start, TAGGED_OUT, now)
    sent, unreachable, unstoppable, failed = [], [], 0, False

    def send(binding, capability, command, params, on_its_way):
        if not reachable(binding, capability):
            unreachable.append(binding.pk)
        sent.append(on_its_way or _queue_stop(machine, actor, now, since, binding, capability, command, params))

    for target in owed:
        send(*target)
    noted = sum(1 for binding, *_ in owed if binding.pk not in cleared)
    controls = len(sent)
    for job in _held_jobs(machine, now):
        try:
            with transaction.atomic():
                target = _hold_job(machine, actor, job, now)
                if target == NO_STOP:
                    unstoppable += 1
                elif target is not None:
                    send(*target)
        except Exception as exc:  # noqa: BLE001 - the other jobs still get their stop; the sweep tries this one again
            failed = True
            logger.error("tagout_job_failed", extra={"job_id": str(job.pk), "error_type": type(exc).__name__})
            audit.record(actor, "devices.adapter_safety_failed", makerspace=machine.makerspace, target=job.device,
                         meta={"step": FAILED_STEP, "machine_id": machine.pk})
    return {"stop_queued": bool(sent) and all(sent) and not unstoppable and not failed,
            "may_still_run": bool(noted) or len(sent) > controls or bool(unstoppable) or failed, "unreachable": bool(unreachable)}


def _bindings(machine, capability):
    return AdapterBinding.objects.select_related("device", "status").filter(
        makerspace_id=machine.makerspace_id, machine_id=machine.pk, capabilities__contains=[capability])


def _owed_stops(machine, now):
    """``(binding, capability, command, params, on_its_way)`` where the machine of a control binding may run."""
    owed = []
    for binding in _bindings(machine, "control"):
        stop = _stop_for(binding, now)
        if stop is not None:
            owed.append((binding, "control", *stop))
    return owed


def _reached(row):
    """Whether the adapter may have this start. A later stop or a tag-out closing it does not take it back."""
    if row.status in (Status.LEASED, Status.SUCCEEDED):
        return True
    return bool(row.attempts) and (row.status in (Status.QUEUED, Status.EXPIRED) or row.result_code in CLOSED_HERE)


# TWO RULES, NEVER ONE (review F24). ``_stop_for`` decides whether a stop is SENT and reads no report that could hold
# it back: one stop too many does no harm, one too few leaves a machine running. ``_note_cleared`` decides only whether
# staff are still warned "may still be running". Never call the second from the first.
def _is_power_off(row):
    return row.command == "power" and row.params == {"on": False}


def _stop_for(binding, now):
    """``(command, params, on_its_way)``, or None when no start reached the adapter since a confirmed stop."""
    rows = AdapterCommand.objects.filter(binding=binding, capability="control").order_by("-created_at", "-id")
    status = getattr(binding, "status", None)  # what the adapter reported
    waiting, confirmed, owed, paused = [], None, None, False
    for row in rows.iterator(chunk_size=50):
        if is_motion_start(row):
            if _reached(row) and not (paused and row.command == "resume"):  # a pause ends a resume, no more
                owed = ("pause", {}) if row.command == "resume" else ("power", {"on": False})
                break
        elif row.status == Status.SUCCEEDED:
            confirmed = confirmed or row  # the latest stop carried out
            if _is_power_off(row):
                break
            paused = True  # only a power off settles an earlier power on
        elif row.status in (Status.QUEUED, Status.LEASED):
            waiting.append(row)
    if owed is None and status is not None and (  # maybe started at the machine itself: a report only ADDS a stop
            confirmed is None or confirmed.completed_at is None or max(filter(None, (  # an adapter's clock may be slow
                status.observed_at, status.received_at))) > confirmed.completed_at):
        if status.payload.get("power") == "on":
            owed = ("power", {"on": False})
        elif status.state == "running":
            owed = ("pause", {})
    if owed is None:
        return None
    return (*owed, any((row.command, row.params) in (owed, ("power", {"on": False}))
                       and still_fetchable(binding, row, now) for row in waiting))


def _note_cleared(binding, now):
    """Whether a fresh report shows that no fetched start is still in effect. When in doubt: False."""
    status = getattr(binding, "status", None)
    if status is None or status.received_at is None or now - status.received_at > REPORT_FRESH or status.state == "running":
        return False
    power = status.payload.get("power")
    if power == "on":
        return False
    fetched, paused = False, False
    rows = AdapterCommand.objects.filter(binding=binding, capability="control").order_by("-created_at", "-id")
    for row in rows.iterator(chunk_size=50):
        if not is_motion_start(row):
            if row.status == Status.SUCCEEDED:
                if _is_power_off(row):
                    break
                paused = True
            continue
        if not _reached(row) or (paused and row.command == "resume"):
            continue
        fetched = True
        # A confirmed start was done by then; any other fetched one may be done until its time to run out has passed.
        done_by = row.completed_at if row.status == Status.SUCCEEDED else row.expires_at
        if done_by is None or min(status.observed_at, status.received_at) <= done_by + CLOCK_DIFFERENCE:
            return False
        if power != "off" and not (row.command == "resume" and status.state == "idle"):
            return False  # "idle" says nothing about the power
    return fetched


def _held_jobs(machine, now):
    """The machine's live jobs, and the fetched ones a stop or tag-out called back lately."""
    from apps.devices.services_commands import JOB_COMMAND_KINDS
    live = Q(state=PrinterJob.State.AWAITING, command__status__in=(JOB.QUEUED, JOB.LEASED, JOB.ACKNOWLEDGED))
    called_back = Q(command__status=JOB.CANCELLED, command__last_error_code__in=(SUPERSEDED, TAGGED_OUT),
                    command__attempts__gt=0, created_at__gte=now - CALLED_BACK_FOR)
    return list(PrinterJob.objects.select_related("command", "device").filter(
        live | called_back, makerspace_id=machine.makerspace_id, machine_id=machine.pk,
        command__kind__in=JOB_COMMAND_KINDS).order_by("created_at", "id"))


def _hold_job(machine, actor, job, now):
    """Cancel a waiting job. Return the stop owed for a fetched one, ``NO_STOP`` where there is none, else None."""
    from apps.devices.services_commands import cancel_command
    lock_job_parents(job.device, PrinterJob.objects.filter(pk=job.pk))
    command = DeviceCommand.objects.select_for_update(of=("self",)).get(pk=job.command_id)
    reached = command.status != JOB.QUEUED or command.attempts > 0
    if command.status in (JOB.QUEUED, JOB.LEASED):
        cancel_command(machine.makerspace, job.device, command, job=job, code=TAGGED_OUT, actor=actor)
    if not reached or _job_stopped(machine, job, command):
        return None
    binding = _bindings(machine, "job.dispatch").filter(device=job.device).first()
    if binding is None:  # the printer protocol itself has no stop
        return NO_STOP
    waiting = AdapterCommand.objects.filter(
        binding=binding, capability="job.dispatch", command="cancel_job", params__job_id=str(job.pk),
        status__in=(Status.QUEUED, Status.LEASED))
    on_its_way = any(still_fetchable(binding, row, now) for row in waiting)
    return (binding, "job.dispatch", "cancel_job", {"job_id": str(job.pk)}, on_its_way)


def _job_stopped(machine, job, command):
    """Whether an adapter confirmed a stop of this job (its own cancel, or cancel or power off of the machine)."""
    ends = (Q(capability="job.dispatch", command="cancel_job", params__job_id=str(job.pk))
            | Q(capability="control", command="cancel") | Q(capability="control", command="power", params__on=False))
    return AdapterCommand.objects.filter(
        ends, binding__machine_id=machine.pk, status=Status.SUCCEEDED, created_at__gt=command.created_at).exists()


def retry_failed_holds(space_id, now):
    """The safety sweep does the clean-up a tag-out could not do (it was saved all the same).

    Nothing that goes wrong here may keep the sweep from switching the space's machines off.
    """
    with keep_going("devices.tagout_hold_retry", makerspace_id=space_id):
        from apps.audit.models import AuditLog
        rows = MachineDowntime.objects.filter(
            makerspace_id=space_id, kind=KIND, ended_at__isnull=True, started_at__gte=now - RETRY_FOR)
        for row in rows:
            failed = AuditLog.objects.filter(
                makerspace_id=space_id, action="devices.adapter_safety_failed", created_at__gte=row.started_at,
                meta__step=FAILED_STEP, meta__machine_id=row.machine_id)
            if not failed.exists():
                continue
            with keep_going("devices.tagout_hold_retry_machine", machine_id=row.machine_id), transaction.atomic():
                lock_tenant(space_id)
                machine = _machine(row.machine_id)
                if machine is not None and open_tagout(machine) is not None:
                    hold_machine(machine, None, since=row.started_at)


def offline_access_until(machine_id, now):
    """Until when an offline access list with people on it, already given out, stays valid; None when none does."""
    return (AdapterAccessCache.objects.filter(binding__machine_id=machine_id, entry_count__gt=0, expires_at__gt=now)
            .order_by("-expires_at").values_list("expires_at", flat=True).first())


def _queue_stop(machine, actor, now, since, binding, capability, command, params):
    if since is not None and AdapterCommand.objects.filter(
            binding=binding, capability=capability, command=command, params=params, created_at__gte=since).exists():
        return True
    if not reachable(binding, capability):
        return False  # nothing would ever fetch it
    from apps.devices.services_adapter_commands import COMMAND_TTL_SECONDS
    from apps.devices.services_adapter_webhook import wake
    row = AdapterCommand.objects.create(
        makerspace=machine.makerspace, device=binding.device, binding=binding,
        device_key_version=binding.device.key_version, capability=capability, command=command, params=params,
        created_by=actor, expires_at=now + timedelta(seconds=COMMAND_TTL_SECONDS))
    audit.record(actor, "devices.adapter_command_queued", makerspace=machine.makerspace, target=binding.device, meta={
        "device_id": str(binding.device_id), "binding_id": str(binding.pk), "capability": capability,
        "command": command, "command_id": str(row.pk)})
    transaction.on_commit(lambda: wake(
        binding.device, "command.queued", binding_id=binding.pk, capability=capability, command=command), robust=True)
    return True
