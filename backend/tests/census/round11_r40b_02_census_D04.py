"""Lot B of the D04 missing register, shard 02: device storage, power rules, offline decisions, sessions and labels."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.round11_r40a_00_census_D04 import (
    EDGE, STEPS, ZERO, Rows, case_of, freeze, no_db, nothing, row, table,
)
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
SECOND = timedelta(seconds=1)


def deployment_capacity(invoke, case, patch):
    from apps.devices import services_adapter_artifact_admission as module
    from apps.operations.models import CloudObjectAccount, CloudObjectReservation
    from apps.storage_capabilities.contracts import CapabilityError
    freeze(case, patch)
    patch.setattr(module, "runtime", NS(configured_contracts=lambda: {"a": NS(identity=NS(fingerprint="f"))}))
    patch.setattr(module, "settings", NS(FREE_OBJECT_CAP_BYTES=100))

    class Pending(Rows):
        def aggregate(self, **kw):
            return {"total": None}
    table(patch, CloudObjectReservation, kind=Pending)
    cutoff = case.now - timedelta(seconds=1800)
    for step, fresh in zip(STEPS, (False, True, True)):
        table(patch, CloudObjectAccount, row("f", used=1, sampled_at=cutoff + step, reason=""))
        if fresh:
            invoke("f", 1)
        else:
            with pytest.raises(CapabilityError, match="refresh"):
                invoke("f", 1)


def watch_consent(invoke, case, patch):
    from apps.devices import services_adapter_artifact_admission as module
    from apps.devices.services_adapter_core import AdapterError
    freeze(case, patch)
    device, binding, body = NS(makerspace_id=1), NS(machine_id=2), {"kind": "audio_recording"}
    for step, watching in zip(STEPS, (False, False, True)):
        watch = lambda pk, at, on: row(pk, binding=on, status=module.AdapterWatch.Status.ACTIVE, audio=True,
                                       record=True, audio_notice_ack=True, expires_at=at)
        table(patch, module.AdapterWatch, watch(1, case.now + step, binding), watch(2, case.now + DAY, "other"))
        if watching:
            invoke(device, binding, body)
        else:
            with pytest.raises(AdapterError):
                invoke(device, binding, body)


def last_off(invoke, case, patch):
    from apps.devices import services_adapter_off_alert as module
    patch.setattr(module, "tell_staff", lambda binding, now: True)
    status = NS(payload={}, observed_at=case.now)

    def binding(created, expires):
        command = row(1, params={"on": False}, created_by_id=None, status=module.Status.QUEUED,
                      created_at=created, expires_at=expires)
        patch.setattr(module, "_power", lambda b: Rows(command))
        return NS(status=status)
    recent = case.now - module.RECENT
    for step, warned in zip(STEPS, (False, True, True)):
        # expired but younger than RECENT is warned about; older is history
        assert invoke(binding(recent + step, case.now - EDGE), case.now) is warned, (case.name, step)
    for step, warned in zip(STEPS, (True, True, False)):
        assert invoke(binding(case.now - SECOND, case.now + step), case.now) is warned, (case.name, step)


def offline_decision(invoke, case, patch):
    from apps.devices import services_adapter_offline as module
    patch.setattr(module, "_check_decision", nothing)
    patch.setattr(module, "intent_sha256", lambda value: "d")
    patch.setattr(module, "scoped_receipt", lambda rows, recovering: None)
    patch.setattr(module.AdapterAccessLog, "objects", Rows())
    binding, device = NS(pk=2), NS(makerspace_id=1)
    ahead = case.now + timedelta(seconds=module.MAX_FUTURE_SECONDS)

    def decide(decided, oldest):
        item = {"operation_id": "00000000-0000-0000-0000-000000000001", "decided_at": decided.timestamp()}
        return invoke(device, binding, item, case.now, oldest)
    # An epoch float resolves a microsecond at these dates only to about a quarter of one, so steps are 2 us.
    for step, refused in ((-2 * EDGE, False), (ZERO, False), (2 * EDGE, True)):
        if refused:
            with pytest.raises(module.AdapterError):
                decide(ahead + step, case.now - DAY)
        else:
            assert decide(ahead + step, case.now - DAY)[0] is False, (case.name, step)
    oldest = case.now - DAY
    with pytest.raises(module._DecisionTooOld):
        decide(oldest - 2 * EDGE, oldest)
    assert decide(oldest, oldest)[1][2] == oldest


def stale_status(invoke, case, patch):
    from apps.devices import services_adapter_safety as module
    space = NS(lifecycle_state="active", LifecycleState=NS(SUSPENDED="suspended"))
    limit = timedelta(seconds=module.FRESH_SECONDS)
    for step, unknown in zip(STEPS, (False, False, True)):
        binding = NS(makerspace=space, status=NS(received_at=case.now - limit - step))
        assert invoke(binding, case.now) is unknown, (case.name, step)


def open_session(invoke, case, patch):
    from apps.devices import services_adapter_safety as module
    from apps.machines.models import MachineSession
    patch.setattr(module, "effective_max_seconds", lambda binding, machine: 600)
    for step, present in zip(STEPS, (False, False, True)):
        table(patch, MachineSession, row(1, machine_id=2, ended_at__isnull=True, ended_at=None,
                                         started_at=case.now - timedelta(seconds=600) + step))
        assert invoke(NS(machine_id=2, machine=None), case.now, closed=True) is present, (case.name, step)
        assert invoke(NS(machine_id=2, machine=None), case.now) is True


def warned_at(invoke, case, patch):
    from apps.devices import services_adapter_safety as module
    freeze(case, patch)
    no_db(patch)
    patch.setattr(module, "keep_going", lambda *a, **k: nullcontext())
    patch.setattr(module, "must_stop", lambda exc: False)
    patch.setattr(module, "audit", NS(record=nothing))
    seen = []
    patch.setattr(module.off_alert, "warn", lambda binding, tell, now: seen.append(now))

    def fails():
        raise RuntimeError
    with pytest.raises(RuntimeError):
        invoke(NS(pk=1, makerspace=None, device=None), "max_session_power_off", fails)
    assert seen == [case.now], (case.name, seen)


def _off_world(patch, module, *offs, later=()):
    class Power(Rows):
        def exclude(self, **kw):
            return Rows(*later)

        def filter(self, *conditions, **lookups):
            if "created_at__gt" in lookups:
                return Power(*later)
            return Power(*Rows(*self.rows).filter(*conditions, **lookups))
    patch.setattr(module.safety, "_power_commands", lambda binding: Power(*offs))


def may_try(invoke, case, patch):
    from apps.devices import services_adapter_session_off as module
    ended = case.now - DAY
    session = NS(started_at=ended - DAY, ended_at=ended)
    binding = NS(pk=1, makerspace_id=1, device=NS(last_seen_at=None), status=None)

    def off(created, *, expires, status=None, attempts=1):
        return row(1, params={"on": False}, created_at=created, status=status or module.Status.FAILED,
                   expires_at=expires, attempts=attempts)
    pause = timedelta(seconds=module.safety.OFF_COOLDOWN_SECONDS)
    for step, again in zip(STEPS, (True, True, False)):
        # the newest one was made `pause` ago, give or take the step
        _off_world(patch, module, off(case.now - pause + step, expires=case.now - EDGE))
        assert invoke(binding, session, case.now) is again, (case.name, "pause", step)
    queued = module.Status.QUEUED
    for step, on_its_way in zip(STEPS, (False, False, True)):
        _off_world(patch, module, off(case.now - DAY / 2, expires=case.now + step, status=queued))
        assert invoke(binding, session, case.now) is not on_its_way, (case.name, "expiry", step)
    done = module.Status.SUCCEEDED
    for step, settled in zip(STEPS, (False, True, True)):
        during = off(ended + step, expires=case.now, status=done)
        during.completed_at = ended
        binding.status = NS(payload={}, observed_at=ended)
        _off_world(patch, module, during)
        assert invoke(binding, session, case.now) is False, (case.name, step, settled)


def owed_session(invoke, case, patch):
    from apps.devices import services_adapter_session_off as module
    patch.setattr(module.safety, "config_of", lambda binding: {"max_session_minutes": 5})
    patch.setattr(module, "_seen_off", lambda *a: False)
    patch.setattr(module, "_used_since", lambda *a: False)
    patch.setattr(module, "_may_try", lambda *a: True)

    def ask(ended, state="busy"):
        session = NS(ended_at=ended)
        patch.setattr(module, "_last_ended_by_limit", lambda pk: session)
        binding = NS(machine_id=1, capabilities=["control"], status=NS(state=state))
        return invoke(binding, case.now) is session
    for step, owed in zip(STEPS, (True, False, False)):
        assert ask(case.now + step) is owed, (case.name, step)
    for step, owed in zip(STEPS, (True, True, False)):
        assert ask(case.now - module.ANY_STATE_FOR - step) is owed, (case.name, "long", step)
        assert ask(case.now - module.ANY_STATE_FOR - step, "idle") is True


def limit_power_off(invoke, case, patch):
    from apps.devices import services_adapter_session_off as module
    seen = []
    session = NS(pk=4, started_at=case.now - DAY)
    patch.setattr(module, "_owed", lambda binding, now: seen.append(now) or session)
    patch.setattr(module.safety, "_lock", nothing)
    patch.setattr(module.safety, "queue_power_off", lambda binding, now, **kw: seen.append(now) or kw["since"])
    assert invoke("binding", case.now) == session.started_at and seen == [case.now] * 3, (case.name, seen)


def stop_instant(case, patch):
    """``validate`` is a closure of ``stop``; the stop command is run and its billing instant is read."""
    from apps.devices import services_adapter_sessions as module
    from apps.machines import sessions_service, sessions_state
    from apps.machines.models import MachineSession
    freeze(case, patch)
    no_db(patch)
    device = NS(makerspace=None, makerspace_id=1, key_version=1)
    session = row(7, makerspace_id=1, machine_id=2, machine=NS(makerspace_id=1), ended_at=None,
                  source=MachineSession.Source.DEVICE, duration_minutes=3)
    table(patch, MachineSession, session)
    for name in ("check_storable", "check", "audit_adapter"):
        patch.setattr(module, name, nothing)
    patch.setattr(module, "validation_before_lookup", lambda check: nullcontext(nothing))
    patch.setattr(module, "adapter_device", lambda *a, **k: device)
    patch.setattr(sessions_state, "require_sessions", nothing)
    patch.setattr(module, "locked_report_binding", lambda *a, **k: NS(pk=3))
    patch.setattr(module, "_owns_session", lambda *a: True)
    patch.setattr(module, "_report_receipts", lambda *a: Rows())
    patch.setattr(module, "intent_sha256", lambda body: "d")
    seen = []
    patch.setattr(module, "checked_minutes", lambda device, s, reported, now, **kw: seen.append(now) or (None, False))
    patch.setattr(module, "resolve_report_replay", lambda **kw: (False, kw["validate"]()))
    patch.setattr(sessions_service, "stop", lambda s, **kw: seen.append(kw["at"]) or s)
    assert module.stop("principal", 7, {})["stopped"] is True
    assert seen == [case.now, case.now], (case.name, seen)


def label_report(invoke, case, patch):
    from apps.devices import services_label_results as module
    freeze(case, patch)
    no_db(patch)
    seen = []
    serializer = lambda **kw: NS(validate_storable=nothing, is_valid=nothing, fields={"operation_id": NS(
        run_validation=lambda value: value)}, validated_data={})
    patch.setattr(module, "LabelResultSerializer", serializer)
    patch.setattr(module, "validation_before_lookup", lambda *a, **k: nullcontext(nothing))
    device = NS(kind="other", key_version=1)
    command = NS(status=module.DeviceCommand.Status.ACKNOWLEDGED)
    patch.setattr(module, "locked_label_device", lambda principal: ("space", device))
    patch.setattr(module, "owned_label", lambda *a, **k: (NS(batch_id=1, result="pending"), command))
    patch.setattr(module, "locked_batch", lambda *a, **k: NS())
    patch.setattr(module.LabelPrintResult, "objects", Rows())
    patch.setattr(module, "resolve_report_replay", lambda **kw: (False, {}))
    patch.setattr(module, "_store_result", lambda space, dev, cmd, label, payload, now: seen.append(now) or "stored")
    assert invoke("principal", 1, {}) == "stored"
    assert invoke("principal", 1, {}, now=case.now - EDGE) == "stored"
    assert seen == [case.now, case.now - EDGE], (case.name, seen)


def lit_bindings(invoke, case, patch):
    from apps.devices.services_shelf_pointer import COMMAND_TTL_SECONDS, MAX_LIGHT_SECONDS
    assert MAX_LIGHT_SECONDS == 600  # the length itself: a changed number fails
    assert COMMAND_TTL_SECONDS == 120  # the length itself: a changed number fails
    from apps.devices import services_shelf_pointer as module
    freeze(case, patch)
    since = case.now - timedelta(seconds=module.MAX_LIGHT_SECONDS + module.COMMAND_TTL_SECONDS)
    command = lambda pk, at, space=1: row(pk, makerspace_id=space, created_by="me", capability="locate.indicate",
                                          created_at=at, params=NS(mode="light"), binding_id=pk)
    table(patch, module.AdapterCommand, *[command(i, since + step) for i, step in enumerate(STEPS)],
          command(9, case.now, 8))
    patch.setattr(module, "_pointers", lambda space: [NS(pk=i) for i in (0, 1, 2, 9)])
    assert [b.pk for b in invoke("me", 1)] == [1, 2], case.name


_A, _S = "devices.services_adapter_artifact_admission", "devices.services_adapter_session_off"
CASES = dict((
    case_of(_A, "_check_deployment_capacity", deployment_capacity),
    case_of(_A, "_validate_links", watch_consent),
    case_of("devices.services_adapter_off_alert", "check_last_off", last_off),
    case_of("devices.services_adapter_offline", "_resolve_decision", offline_decision),
    case_of("devices.services_adapter_safety", "_may_be_in_use", stale_status),
    case_of("devices.services_adapter_safety", "_member_present", open_session),
    case_of("devices.services_adapter_safety", "_safety_step", warned_at),
    case_of(_S, "_may_try", may_try),
    case_of(_S, "_owed", owed_session),
    case_of(_S, "power_off_after_limit", limit_power_off),
    (key("devices.services_adapter_sessions", "stop.validate"), stop_instant),
    case_of("devices.services_label_results", "report_payload", label_report),
    case_of("devices.services_shelf_pointer", "_lit_by", lit_bindings),
))
