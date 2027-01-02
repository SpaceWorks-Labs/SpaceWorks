"""Server-enforced safety (decision 311/312): area-clear gate, idle auto-off, session-ending notice.

The adapter only REPORTS (``status`` and ``safety.area_cleared``); the rules live in ``AdapterBinding.config``
(``caps/safety.py`` CONFIG) and are enforced here: in the access decision and the job lease (``area_blocked``) and
by a periodic sweep (``sweep_safety``) that powers an idle machine off through the ordinary control command queue.
A sweep problem in one binding never stops the others.
"""
import math
from datetime import datetime, timedelta, timezone as dt_timezone

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.devices.adapters.caps.safety import CONFIG, PROFILE
from apps.devices.adapters.schema import errors
from apps.devices.models import AdapterBinding, AdapterCommand, AdapterStatus, Device
from apps.devices import services_adapter_off_alert as off_alert
from apps.devices.services_locks import lock_tenant
from apps.operations.sweep_isolation import keep_going, must_stop

ENDING_SOON_SECONDS = 300
OFF_COOLDOWN_SECONDS = 600
FRESH_SECONDS = 300


def own_config(binding):
    """The binding's own overrides, or an empty config if it was never set or is not valid."""
    config = binding.config if isinstance(binding.config, dict) else {}
    return {} if errors(CONFIG, config) else config


def type_defaults(binding):
    """The safety profile of the binding's machine type (decision 311a), or {}."""
    from apps.devices.models import AdapterTypeProfile
    if binding.machine_id is None:
        return {}
    row = AdapterTypeProfile.objects.filter(
        makerspace_id=binding.makerspace_id, machine_type_id=binding.machine.machine_type_id).first()
    config = row.config if row and isinstance(row.config, dict) else {}
    return {} if errors(PROFILE, config) else config


def config_of(binding):
    """Effective config: the machine type's profile with the binding's own overrides on top."""
    return {**type_defaults(binding), **own_config(binding)}


def config_view(binding):
    """Console read-back: the binding's own overrides plus every effective key with where it comes from."""
    own = own_config(binding)
    effective = {key: {"value": value, "source": "type"} for key, value in type_defaults(binding).items()}
    effective.update({key: {"value": value, "source": "binding"} for key, value in own.items()})
    return {"config": own, "effective_config": effective}


def area_blocked(binding):
    """True when the binding demands an area-clear confirmation (or the adapter reported not-clear) and has none."""
    if "safety" not in binding.capabilities:
        return False
    status = AdapterStatus.objects.filter(binding=binding).first()
    clear = status.payload.get("area_clear") if status is not None else None
    if clear is False:
        return True
    return bool(config_of(binding).get("require_area_clear")) and clear is not True


def clear_area_marker(binding):
    """A job lease or session start consumes the confirmation: the next one needs a fresh ``safety.area_cleared``."""
    status = AdapterStatus.objects.select_for_update().filter(binding=binding).first()
    if status is not None and config_of(binding).get("require_area_clear") and status.payload.get("area_clear"):
        status.payload = {**status.payload, "area_clear": False}
        status.save(update_fields=["payload"])


def track_idle(previous, state, observed, power=None):
    """The ``idle_since`` stamp the status store keeps: when the current unbroken idle stretch began (else None).

    Switching the machine on, also with its own button, begins a new stretch: somebody has just come to use it.
    """
    if state != "idle":
        return None
    if (previous is not None and previous.state == "idle" and previous.payload.get("idle_since")
            and not _switched_on(previous, power)):
        return previous.payload["idle_since"]
    return int(observed.timestamp())


def _switched_on(previous, power):
    return previous is not None and previous.payload.get("power") == "off" and power == "on"


def track_switched_on(previous, observed, power):
    """The ``switched_on_at`` stamp the status store keeps: when a machine that was off last reported on (else None)."""
    if _switched_on(previous, power):
        return int(observed.timestamp())
    return previous.payload.get("switched_on_at") if previous is not None else None


def effective_max_seconds(binding, machine):
    """The session length cap: the shorter of the machine policy and the adapter config (type profile + override)."""
    from apps.devices.services_adapter_access import policy_max_seconds
    policy = policy_max_seconds(machine)
    own = config_of(binding).get("max_session_minutes")
    return min(policy, own * 60) if own else policy


def _lock(binding):
    """Tenant before device, like every lease and ack: a power off also closes waiting starts and jobs."""
    lock_tenant(binding.makerspace_id)
    Device.objects.select_for_update().get(pk=binding.device_id)


def _power_commands(binding):
    return AdapterCommand.objects.filter(binding=binding, capability="control", command="power")


def _last_power(binding):
    return _power_commands(binding).order_by("-created_at", "-id").first()


def _already_off(binding, now, since=None):
    """Whether the machine's last power command is a recent power off that is on its way or was done.

    A power on that came later, a power off that failed or expired, and one from before ``since`` (the start of this
    session or idle stretch) do not count: the machine may be on (screens-02b-r5 F5).
    """
    last = _last_power(binding)
    if (last is None or last.params.get("on") is not False or last.created_at < now - timedelta(seconds=OFF_COOLDOWN_SECONDS)
            or last.status in (AdapterCommand.Status.FAILED, AdapterCommand.Status.EXPIRED)
            or (since is not None and last.created_at < since)):
        return False
    status = getattr(binding, "status", None)
    return not (status is not None and last.completed_at is not None and status.payload.get("power") == "on"
                and status.observed_at > last.completed_at)  # switched on again with its own button


def _member_present(binding, now, *, closed=False):
    """Whether a session is open. A closed space ends none, so there one past its longest time counts for nobody."""
    from apps.machines.models import MachineSession
    if binding.machine_id is None:
        return False
    sessions = MachineSession.objects.filter(machine_id=binding.machine_id, ended_at__isnull=True)
    if closed:
        sessions = sessions.filter(
            started_at__gt=now - timedelta(seconds=effective_max_seconds(binding, binding.machine)))
    return sessions.exists()


def power_off_if_idle(binding, now, *, closed=False):
    """Queue ``control power off`` for an idle, unattended machine whose idle stretch exceeded the configured minutes."""
    minutes = config_of(binding).get("auto_off_idle_minutes")
    if not minutes or "control" not in binding.capabilities or binding.status.state != "idle":
        return False
    since = binding.status.payload.get("idle_since")
    if since is None or now.timestamp() - since < minutes * 60 or binding.status.payload.get("power") == "off":
        return False
    _lock(binding)  # nobody can start a session between the check and the power off
    last = _last_power(binding)
    if last is not None and last.params.get("on") is not False:  # who switched it on gets the full time to begin
        since = max(since, (last.completed_at or last.created_at).timestamp())
    if now.timestamp() - since < minutes * 60 or _member_present(binding, now, closed=closed):
        return False
    began = datetime.fromtimestamp(since, dt_timezone.utc)
    offs = _power_commands(binding).filter(params__on=False, created_at__gte=began)
    if offs.filter(created_at__gte=now - timedelta(seconds=OFF_COOLDOWN_SECONDS)).exists():
        return False  # tried in this idle stretch; one that failed is tried again after the cooldown
    if offs.filter(status=AdapterCommand.Status.SUCCEEDED, completed_at__gt=binding.status.received_at).exists():
        return False  # done, and the bridge has reported nothing since
    return queue_power_off(binding, now, reason="idle", since=began, idle_minutes=int((now.timestamp() - since) // 60))


def queue_power_off(binding, now, *, reason, since=None, **meta):
    """Queue ``control power off`` on the binding's own queue (system action, no staff actor) and audit it."""
    _lock(binding)
    if "control" not in binding.capabilities or _already_off(binding, now, since):
        return False
    row = AdapterCommand.objects.create(
        makerspace_id=binding.makerspace_id, device=binding.device, binding=binding,
        device_key_version=binding.device.key_version, capability="control", command="power", params={"on": False},
        expires_at=now + timedelta(seconds=600))
    from apps.devices.services_adapter_commands import supersede_starts
    supersede_starts(row, now)
    audit.record(None, "devices.adapter_auto_off", makerspace=binding.makerspace, target=binding.device, meta={
        "device_id": str(binding.device_id), "binding_id": str(binding.pk), "command_id": str(row.pk),
        "reason": reason, **meta})
    from apps.devices.services_adapter_webhook import wake
    wake(binding.device, "command.queued", binding_id=binding.pk, capability="control", command="power")
    return True


def enforce_session_limits(binding, now):
    """(ended, notified): warn at T-5 minutes, then end a session past the cap and queue power off (like idle).

    The cap is ``effective_max_seconds``. Only an adapter-configured cap (type profile or binding) is enforced here;
    the machine policy's own maximum keeps being the session service's job.
    """
    from apps.devices.adapter_notifications import notify_session_ending
    from apps.machines.models import MachineSession
    from apps.machines.sessions_rules import SessionRefused
    from apps.machines.sessions_service import stop
    if binding.machine_id is None:
        return 0, 0
    ended = notified = 0
    configured = bool(config_of(binding).get("max_session_minutes"))
    for session in MachineSession.objects.select_related("machine__makerspace", "machine__machine_type", "member").filter(
            machine_id=binding.machine_id, ended_at__isnull=True):
        remaining = session.started_at + timedelta(seconds=effective_max_seconds(binding, session.machine)) - now
        if remaining <= timedelta(0):
            if not configured:
                continue
            try:
                stop(session, actor=None, reason=MachineSession.StopReason.MAX_LENGTH, at=now)
            except SessionRefused:
                continue
            ended += 1
            _safety_step(binding, "max_session_power_off", queue_power_off, binding, now,
                         reason="max_session", since=session.started_at, session_id=session.pk)
        elif remaining <= timedelta(seconds=ENDING_SOON_SECONDS):
            notified += bool(notify_session_ending(binding, session, math.ceil(remaining.total_seconds() / 60)))
    return ended, notified


def _safety_step(binding, step, operation, *args, **kwargs):
    with keep_going("devices.adapter_safety", binding_id=str(binding.pk), step=step):
        try:
            with transaction.atomic():
                return operation(*args, **kwargs)
        except Exception as exc:
            if not must_stop(exc):
                audit.record(None, "devices.adapter_safety_failed", makerspace=binding.makerspace, target=binding.device,
                             meta={"binding_id": str(binding.pk), "step": step})
                if step.endswith("_power_off"):
                    off_alert.warn(binding, off_alert.tell_staff, timezone.now())
            raise
    return None


def _may_be_in_use(binding, now):
    """A backup refuses status reports while people go on working, so an older "idle" says nothing about now.

    In a paused space nobody can start a session, so there the last report stands.
    """
    paused = binding.makerspace.lifecycle_state == binding.makerspace.LifecycleState.SUSPENDED
    return not paused and now - binding.status.received_at > timedelta(seconds=FRESH_SECONDS)


def _sweep_binding(binding, now, counts, *, closed):
    off_alert.warn(binding, off_alert.check_last_off, now)  # before a retry hides the one that failed
    if closed:  # only the idle power off: ending a session there would write records and could cut a person's time
        if _may_be_in_use(binding, now):
            return
    else:
        ended, warned = _safety_step(binding, "session_limits", enforce_session_limits, binding, now) or (0, 0)
        counts["session_ended"] += ended
        counts["ending_soon"] += warned
        from apps.devices.services_adapter_session_off import power_off_after_limit
        counts["auto_off"] += bool(_safety_step(
            binding, "max_session_power_off", power_off_after_limit, binding, now))
    counts["auto_off"] += bool(_safety_step(
        binding, "idle_power_off", power_off_if_idle, binding, now, closed=closed))


def sweep_safety(*, now=None):
    """Periodic server-side safety pass. Returns counters; each binding is isolated from the others' failures.

    The idle power off also runs in a paused, read-only or backed-up space (decision 2352); a move stays closed, and
    an archived space takes no commands any more.
    """
    from apps.devices.adapter_access import adapters_enabled
    from apps.makerspaces.models import Makerspace
    from apps.space_controls.machine_stops import only_stops, stops_context
    from apps.space_controls.write_policy import retention_makerspaces
    from apps.tenant_migration.gate_runtime import fanout_tenant_write
    from apps.devices.tagout_hold import retry_failed_holds
    now = now or timezone.now()
    counts = {"auto_off": 0, "ending_soon": 0, "session_ended": 0, "skipped": 0}
    space_ids = AdapterBinding.objects.filter(
        enabled=True, makerspace__in=retention_makerspaces(Makerspace.objects.all()),
    ).values_list("makerspace_id", flat=True).distinct().order_by("makerspace_id")
    for space_id in space_ids:
        if not adapters_enabled(space_id):
            continue
        # One space never keeps the machines of the others running.
        with keep_going("devices.adapter_safety_space", makerspace_id=space_id), stops_context(), fanout_tenant_write(
                space_id, operation="devices.adapter_safety", counts=counts) as should_process:
            if not should_process:
                continue
            closed = only_stops(space_id)
            retry_failed_holds(space_id, now)  # a tag-out whose clean-up failed
            bindings = AdapterBinding.objects.select_related("device", "status", "machine", "makerspace").filter(
                makerspace_id=space_id, enabled=True, status__isnull=False, device__status="active")
            for binding in bindings:
                _sweep_binding(binding, now, counts, closed=closed)
    return counts
