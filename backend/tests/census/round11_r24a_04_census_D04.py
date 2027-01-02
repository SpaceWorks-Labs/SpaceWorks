"""Round 24A shard 04 (decisions 627, 760, 898): adapter device protocol clocks (ELAPSED seconds, never a tenant day) against a real enrolled adapter in a New York space.

* ``services_adapter_access.authorize`` / ``services_adapter_sessions.start``  the request clock is the access-log instant and the NFC credential's ``last_used_at`` (whole microsecond clock, no local-day rounding)
* ``services_adapter_offline.reconcile``  a decision is stored while ``decided_at >= now - 7 d`` (inclusive; one second older is ``decided_too_old``) and refused when ``decided_at > now + 300 s`` (strict)
* ``services_adapter_safety.enforce_session_limits``  a session past its cap (``remaining <= 0``, inclusive) is stopped; one inside the last 300 s is only warned
* ``services_adapter_sessions.stop``  the stop instant is the frozen clock (the session ends at ``now``)
* ``services_adapter_status.ingest_events``  an event is stored with ``received_at = now`` and refused when ``observed_at > now + 300 s`` (strict)
* ``views_heartbeat.DeviceHeartbeatView.post``  the heartbeat stamps ``last_seen_at`` with the request clock
"""
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r22a_world_census_D04 import EDGE, adapter_world, freeze
from tests.census.scenarios_census_D04 import key

CAPS = ("status", "events", "control", "access.authorize", "session.start", "session.stop", "access.cache", "safety")
SECOND = timedelta(seconds=1)


def _world(case):
    from apps.machines.sessions_state import FEATURE
    from tests.parity_0120.adapter_api.adapter_case import CHILDREN
    return adapter_world(case, caps=CAPS, features=("machines.integrations", *CHILDREN, FEATURE))  # starting and stopping ask for the sessions switch


def _credential(world, value):
    from apps.devices.models import AdapterCredential
    from apps.devices.services_adapter_core import credential_digest
    AdapterCredential.objects.filter(makerspace=world["space"], user=world["manager"], kind="nfc").delete()  # one live credential per member and kind
    return fill(AdapterCredential, {type(world["space"]): world["space"], type(world["manager"]): world["manager"]}, makerspace=world["space"], user=world["manager"], kind="nfc",
                digest=credential_digest(world["space"].pk, "nfc", value))


def _used(invoke, case, patch, body):
    from apps.devices.models import AdapterAccessLog, AdapterCredential
    world = _world(case)  # ONE enrolled adapter: the census refuses a second signed HTTP enrolment once the first call holds source-gate locks
    for index, at in enumerate((case.bounds[1] - EDGE, case.bounds[1])):
        value = uuid4().hex
        credential = _credential(world, value) if index == 0 else None  # a known credential first (its ``last_used_at`` is stamped), then an unknown one
        freeze(patch, at)
        invoke(world["principal"], {"binding_id": world["binding_id"], "credential": {"type": "nfc", "value": value}, **body})
        if credential is not None:
            assert AdapterCredential.objects.get(pk=credential.pk).last_used_at == at, (case.name, at)
        assert AdapterAccessLog.objects.filter(device=world["device"], created_at=at).exists(), (case.name, at)  # a decision log row carries exactly the request clock


def authorize(invoke, case, patch):
    _used(invoke, case, patch, {})


def session_start(invoke, case, patch):
    _used(invoke, case, patch, {})


def reconcile(invoke, case, patch):
    from apps.devices.adapter_access import adapter_device
    from apps.devices.models import AdapterAccessLog
    from apps.devices.services_adapter_offline import DEFAULT_MAX_AGE, MAX_FUTURE_SECONDS
    from apps.devices.services_adapter_core import AdapterError
    end = case.bounds[1]
    epoch = int(end.timestamp())
    freeze(patch, end)
    world = _world(case)
    assert adapter_device(world["principal"]) is not None
    for offset, expected in ((-DEFAULT_MAX_AGE, "stored"), (-DEFAULT_MAX_AGE - 1, "rejected"), (MAX_FUTURE_SECONDS, "stored"), (MAX_FUTURE_SECONDS + 1, None)):
        decision = {"operation_id": str(uuid4()), "binding_id": world["binding_id"], "allowed": False, "decided_at": epoch + offset}
        if expected is None:
            with pytest.raises(AdapterError):
                invoke(world["principal"], {"decisions": [decision]})
            continue
        out = invoke(world["principal"], {"decisions": [decision]})
        assert out["results"][0]["result"] == expected, (case.name, offset)
        assert AdapterAccessLog.objects.filter(operation_id=decision["operation_id"]).exists() is (expected == "stored"), (case.name, offset)


def session_limits(invoke, case, patch):
    from apps.devices.models import AdapterBinding
    from apps.devices import adapter_notifications
    from apps.machines.models import MachineSession
    end = case.bounds[1]
    warned = []
    patch.setattr(adapter_notifications, "notify_session_ending", lambda binding, session, minutes: warned.append(session.pk) or True)
    world = _world(case)
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    binding.config = {"max_session_minutes": 30}
    binding.save(update_fields=["config"])
    for remaining, state in ((SECOND * 301, "open"), (SECOND * 300, "warned"), (EDGE, "warned"), (timedelta(0), "ended")):
        started = end - timedelta(minutes=30) + remaining
        session = fill(MachineSession, {type(world["space"]): world["space"], type(world["manager"]): world["manager"]}, machine=world["machine"],
                       machine_type=world["machine"].machine_type, member=world["manager"], started_at=started)
        before = len(warned)
        ended, notified = invoke(binding, end)
        after = MachineSession.objects.get(pk=session.pk)
        assert (after.ended_at is not None) is (state == "ended"), (case.name, remaining)  # remaining <= 0 is inclusive
        assert (len(warned) - before == 1) is (state == "warned") and notified == (state == "warned"), (case.name, remaining)
        assert ended == (state == "ended"), (case.name, remaining)
        if state != "ended":  # a closed session is final (DB guard); the other probes' sessions are closed here so the next sees only its own
            MachineSession.objects.filter(pk=session.pk).update(ended_at=end)


def session_stop(invoke, case, patch):
    from apps.machines.models import MachineSession
    from apps.devices.services_adapter_sessions import binding_generation
    world = _world(case)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        session = fill(MachineSession, {type(world["space"]): world["space"], type(world["manager"]): world["manager"]}, machine=world["machine"],
                       machine_type=world["machine"].machine_type, member=world["manager"], started_at=at - timedelta(minutes=20),
                       source=MachineSession.Source.DEVICE, device_job_ref=binding_generation(world["binding"], world["device"].key_version))  # as `start` stores it
        freeze(patch, at)
        out = invoke(world["principal"], session.pk, {"reason": "device"})
        assert out["stopped"] is True, (case.name, at)
        assert MachineSession.objects.get(pk=session.pk).ended_at == at, (case.name, at)


def ingest_events(invoke, case, patch):
    from apps.devices.models import AdapterEvent
    from apps.devices.services_adapter_core import AdapterError
    end = case.bounds[1]
    epoch = int(end.timestamp())
    freeze(patch, end)
    world = _world(case)
    for offset, accepted in ((300, True), (301, False)):
        item = {"operation_id": str(uuid4()), "type": "adapter.note", "observed_at": epoch + offset, "data": {"message": "census"}}
        if accepted:
            assert invoke(world["principal"], {"events": [item]})["results"][0]["result"] == "stored", (case.name, offset)
            row = AdapterEvent.objects.get(operation_id=item["operation_id"])
            assert row.received_at == end and row.observed_at == end + timedelta(seconds=offset), (case.name, offset)
        else:
            with pytest.raises(AdapterError):
                invoke(world["principal"], {"events": [item]})


def heartbeat(invoke, case, patch):
    from apps.devices import views_heartbeat
    from apps.devices.models import Device
    world = _world(case)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        Device.objects.filter(pk=world["device"].pk).update(last_seen_at=None)
        freeze(patch, at)
        invoke(views_heartbeat.DeviceHeartbeatView(), NS(body=b"", user=world["principal"]))
        assert Device.objects.get(pk=world["device"].pk).last_seen_at == at, (case.name, at)


def _case(module, name, run):
    operation = key(module, name)
    return operation, callable_case(operation, run)


CASES = dict((
    _case("devices.services_adapter_access", "authorize", authorize),
    _case("devices.services_adapter_sessions", "start", session_start),
    _case("devices.services_adapter_offline", "reconcile", reconcile),
    _case("devices.services_adapter_safety", "enforce_session_limits", session_limits),
    _case("devices.services_adapter_sessions", "stop", session_stop),
    _case("devices.services_adapter_status", "ingest_events", ingest_events),
    _case("devices.views_heartbeat", "DeviceHeartbeatView.post", heartbeat),
))
DATABASE_CASES = set(CASES)

# These functions read no clock any more: they leave the census registry and keep running as ordinary tests
# (test_moved_time_rules_census_D04.py). Where each rule is read now is named beside it.
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/devices/services_adapter_sessions.py::stop",  # services_adapter_sessions.stop.validate
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
