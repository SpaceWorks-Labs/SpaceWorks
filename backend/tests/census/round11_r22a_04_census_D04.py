"""Round 22A shard 04 (decisions 627, 760, 898): device command leases, adapter clock replies, command expiry and telemetry / position windows.

Device protocol windows are ELAPSED seconds (a command lease, the 10 minute adapter command TTL, a 6 hour default chart window, a 5 minute position freshness), never a tenant day, so each proof is the
exact microsecond rule against a real enrolled device (``tests.parity_0120.adapter_api.adapter_case`` / ``tests.devices.printer_helpers.printer_case``) in a New York space.

* ``services_commands.lease_command``    a queued command is leased when ``next_attempt_at <= now`` (inclusive); the lease lasts ``DEVICE_COMMAND_LEASE_SECONDS``
* ``services_commands.acknowledge``      a lease acknowledges while ``lease_expires_at > now`` (strict): AT the expiry instant the lease is expired and requeued
* ``services_adapter_config.server_time``  the signed reply carries the whole epoch seconds of the clock
* ``services_adapter_hello.hello``       ``hello_at`` is the stored request instant and the reply carries its whole epoch seconds
* ``services_adapter_commands.enqueue``  a queued adapter command expires ``COMMAND_TTL_SECONDS`` (600) after the clock
* ``services_adapter_history.read``      the default chart window is ``[now - 6 h, now]``, both ends inclusive
* ``services_adapter_locate.latest_position``  a calibration position is fresh while ``received_at >= now - 300 s`` (inclusive)
"""
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r22a_world_census_D04 import adapter_world, EDGE, freeze
from tests.census.scenarios_census_D04 import key

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
SECOND = timedelta(seconds=1)


def _k(module, name):
    return key(module, name)


def epoch(at):
    return (at - EPOCH) // SECOND


_adapter = adapter_world


def lease(invoke, case, patch):
    from django.conf import settings
    from apps.devices.models import DeviceCommand
    from tests.devices.printer_helpers import printer_case
    world = printer_case("r22a-" + uuid4().hex[:10])
    end = case.bounds[1]
    command = DeviceCommand.objects.get(pk=world["job"].command_id)
    for at, leased in zip((end - EDGE, end, end + EDGE), (False, True, True), strict=True):
        DeviceCommand.objects.filter(pk=command.pk).update(status="queued", attempts=0, lease_token_digest=None, lease_expires_at=None, next_attempt_at=end)
        payload = invoke(world["principal"], now=at)
        assert (payload is not None) is leased, (case.name, at)
        if leased:
            row = DeviceCommand.objects.get(pk=command.pk)
            assert row.lease_expires_at == at + timedelta(seconds=settings.DEVICE_COMMAND_LEASE_SECONDS), (case.name, at)  # elapsed seconds


def acknowledge(invoke, case, patch):
    from django.conf import settings
    from apps.devices.errors_printers import LeaseExpired
    from apps.devices.models import DeviceCommand
    from apps.devices.services_commands import lease_command
    from tests.devices.printer_helpers import printer_case
    world = printer_case("r22a-" + uuid4().hex[:10])
    end = case.bounds[1]
    command = DeviceCommand.objects.get(pk=world["job"].command_id)
    for at, accepted in zip((end - EDGE, end, end + EDGE), (True, False, False), strict=True):
        start = end - timedelta(seconds=settings.DEVICE_COMMAND_LEASE_SECONDS)
        DeviceCommand.objects.filter(pk=command.pk).update(status="queued", attempts=0, lease_token_digest=None, lease_expires_at=None, next_attempt_at=start, acknowledged_at=None)
        token = lease_command(world["principal"], now=start)["lease_token"]
        assert DeviceCommand.objects.get(pk=command.pk).lease_expires_at == end, case.name  # leased for exactly the lease length
        if accepted:
            assert invoke(world["principal"], command.pk, token, now=at).status == "acknowledged", (case.name, at)
        else:
            with pytest.raises(LeaseExpired):
                invoke(world["principal"], command.pk, token, now=at)  # strict: AT lease_expires_at the lease is expired


def server_time(invoke, case, patch):
    world = _adapter(case)
    for at in (case.now - EDGE, case.now, case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        reply = invoke(world["principal"], "r22a-nonce-" + uuid4().hex[:12])
        assert reply["server_time"] == epoch(at), (case.name, at)  # whole epoch seconds, floored


def hello(invoke, case, patch):
    from apps.devices.models import AdapterProfile
    world = _adapter(case)
    data = {"protocol_version": 1, "adapter_kind": "fdm_printer", "capabilities": [{"name": "status", "version": 1}]}
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        reply = invoke(world["principal"], dict(data))
        assert reply["server_time"] == epoch(at), (case.name, at)
        assert AdapterProfile.objects.get(device=world["device"]).hello_at == at, (case.name, at)


def enqueue(invoke, case, patch):
    from apps.devices.services_adapter_commands import COMMAND_TTL_SECONDS
    world = _adapter(case)
    for at in (case.bounds[1] - EDGE, case.bounds[1]):
        freeze(patch, at)
        row = invoke(world["manager"], world["binding_id"], "control", "pause", {})
        assert row.expires_at == at + timedelta(seconds=COMMAND_TTL_SECONDS), (case.name, at)  # elapsed 600 s, never a local day


def history(invoke, case, patch):
    from apps.devices.models import AdapterBinding, AdapterTelemetryPoint
    from apps.devices.services_adapter_history import RAW
    world = _adapter(case)
    binding = AdapterBinding.objects.get(pk=world["binding_id"])
    now = case.bounds[1]
    freeze(patch, now)
    since = now - timedelta(hours=6)
    points = {name: fill(AdapterTelemetryPoint, {}, makerspace=world["space"], binding=binding, series="temp", resolution=RAW, ts=ts, avg=1.0, min=1.0, max=1.0)
              for name, ts in (("before", since - EDGE), ("since", since), ("until", now), ("after", now + EDGE))}
    got = {row["ts"] for row in invoke(world["manager"], world["binding_id"], {"series": "temp", "resolution": str(RAW)})["points"]}
    assert got == {since, now}, (case.name, got)  # [now - 6 h, now], both ends inclusive
    assert points["before"].ts not in got and points["after"].ts not in got, case.name


def latest_position(invoke, case, patch):
    from apps.devices.models import AdapterBinding, AdapterEvent
    world = _adapter(case, extra=("locate.calibrate",))
    end = case.bounds[1]
    fresh = timedelta(seconds=300)
    for at, present in zip((end - EDGE, end, end + EDGE), (True, True, False), strict=True):
        pointer = AdapterBinding.objects.create(makerspace=world["space"], device=world["device"], target_type="space", target_id="pointer-" + uuid4().hex[:8],
                                                capabilities=["locate.calibrate"], created_by=world["manager"])  # adapter events are append-only: a fresh binding per probe
        AdapterEvent.objects.create(makerspace=world["space"], device=world["device"], binding=pointer, operation_id=uuid4(), event_type="calibration.position",
                                    capability="locate.calibrate", observed_at=end - fresh, received_at=end - fresh, data={"pose": {"x": 1}})
        freeze(patch, at)
        assert (invoke(world["manager"], pointer.pk) is not None) is present, (case.name, at)  # fresh while received_at >= now - 300 s


def _case(module, name, run):
    return _k(module, name), callable_case(_k(module, name), run)


CASES = dict((
    _case("devices.services_commands", "lease_command", lease),
    _case("devices.services_commands", "acknowledge", acknowledge),
    _case("devices.services_adapter_config", "server_time", server_time),
    _case("devices.services_adapter_hello", "hello", hello),
    _case("devices.services_adapter_commands", "enqueue", enqueue),
    _case("devices.services_adapter_history", "read", history),
    _case("devices.services_adapter_locate", "latest_position", latest_position),
))
DATABASE_CASES = set(CASES)
