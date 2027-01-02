"""The power off at the end of a session that ran too long, repeated until it is done (screens-02b-r6 F3).

``enforce_session_limits`` ends the session and queues one power off. The bridge may be offline or answer ``failed``,
or queueing it may break; then the machine stays on with nobody signed in. The same sweep asks here every minute
whether that power off is still owed. At most one is on its way, and none is queued for a bridge that is not heard.
"""
from datetime import timedelta

from apps.audit.models import AuditLog
from apps.devices import services_adapter_safety as safety
from apps.devices.models import AdapterCommand, PrinterJob

STEP = "max_session_power_off"
QUICK_TRIES, SLOW_PAUSE = 6, timedelta(hours=1)
ANY_STATE_FOR = timedelta(days=1)
Status = AdapterCommand.Status
NOT_DONE = (Status.FAILED, Status.EXPIRED)


def power_off_after_limit(binding, now):
    """Queue the power off again if the last session's end still owes it. Returns whether one was queued."""
    if _owed(binding, now) is None:
        return False
    safety._lock(binding)  # nobody can start a session between the check and the power off
    session = _owed(binding, now)
    return session is not None and safety.queue_power_off(
        binding, now, reason="max_session", since=session.started_at, session_id=session.pk)


def _owed(binding, now):
    """The session whose power off is still to be done and may be tried now, else None."""
    if (binding.machine_id is None or "control" not in binding.capabilities
            or not safety.config_of(binding).get("max_session_minutes")):
        return None
    session = _last_ended_by_limit(binding.machine_id)
    if session is None or session.ended_at >= now:  # ended in this very sweep, which has just tried
        return None
    if now - session.ended_at > ANY_STATE_FOR and binding.status.state != "idle":
        return None  # so long after, work that is going on belongs to somebody else
    if _seen_off(binding, session) or _used_since(binding, session.ended_at):
        return None
    return session if _may_try(binding, session, now) else None


def _last_ended_by_limit(machine_id):
    from apps.machines.models import MachineSession
    sessions = MachineSession.objects.filter(machine_id=machine_id)
    if sessions.filter(ended_at__isnull=True).exists():
        return None
    last = sessions.order_by("-started_at", "-pk").first()
    return last if last is not None and last.stop_reason == MachineSession.StopReason.MAX_LENGTH else None


def _seen_off(binding, session):
    status = binding.status
    return status.payload.get("power") == "off" and status.observed_at >= session.ended_at


def _used_since(binding, ended_at):
    """Somebody switched the machine on, resumed it, sent it a job or opened a supervised session after ``ended_at``."""
    from apps.machines.models import SupervisedSession
    if (binding.status.payload.get("switched_on_at") or 0) >= ended_at.timestamp():
        return True
    starts = AdapterCommand.objects.filter(
        binding__machine_id=binding.machine_id, capability="control", command__in=("power", "resume"),
        created_at__gte=ended_at).exclude(status__in=NOT_DONE)
    if any(row.command == "resume" or row.params.get("on") is not False for row in starts):
        return True
    return (PrinterJob.objects.filter(machine_id=binding.machine_id, created_at__gte=ended_at).exclude(
                state=PrinterJob.State.CANCELLED).exists()
            or SupervisedSession.objects.filter(machine_id=binding.machine_id, closed_at__isnull=True).exists())


def _may_try(binding, session, now):
    offs = list(safety._power_commands(binding).filter(
        params__on=False, created_at__gte=session.started_at).order_by("created_at", "id"))
    if not offs:
        # Only a power off that could not be queued at all: not a session that another rule ended.
        return AuditLog.objects.filter(
            makerspace_id=binding.makerspace_id, action="devices.adapter_safety_failed",
            created_at__gte=session.ended_at, meta__binding_id=str(binding.pk), meta__step=STEP).exists()
    after_end = [row for row in offs if row.created_at >= session.ended_at]
    if any(row.status == Status.SUCCEEDED for row in after_end):
        return False
    last = offs[-1]
    if last.status == Status.SUCCEEDED:  # done during the session, unless the machine was switched on after that
        later = safety._power_commands(binding).filter(created_at__gt=last.created_at).exclude(status__in=NOT_DONE)
        if any(row.params.get("on") is not False for row in later):
            return True
        status = binding.status
        return status.payload.get("power") == "on" and status.observed_at > last.completed_at
    if last.status not in NOT_DONE and last.expires_at > now:
        return False  # on its way
    pause = timedelta(seconds=safety.OFF_COOLDOWN_SECONDS) if len(after_end) < QUICK_TRIES else SLOW_PAUSE
    if now - last.created_at < pause:
        return False
    # Never fetched: a new one is of use only once the bridge is heard again.
    heard = binding.device.last_seen_at
    return last.attempts > 0 or (heard is not None and heard > last.created_at)
