"""Round 11 round-11 shard 06 (decision 832): adapter safety - the idle auto-off, its queued command and the safety sweep.

ONE adapter binding world: a machine binding with the ``control`` capability, ``auto_off_idle_minutes = 10`` and a stored status whose
payload says the machine went idle at ``idle_since`` (epoch seconds, server kept). A fresh tenant per probe where the call queues a command (a queued
command makes the next probe look "already off"); probe clocks ``end - 1us``, ``end``, ``end + 1us`` of the New York scenario day:

* ``services_adapter_safety.power_off_if_idle``  the idle stretch must have lasted ``minutes * 60`` ELAPSED seconds: ``now - since < 600``
  refuses (strict), the instant it reaches 600 s the power-off is queued
* ``services_adapter_safety.sweep_safety``  one binding, three sweeps: nothing at ``end - 1us``, the auto-off AT ``end``, and nothing again
  one microsecond later (the queued power-off makes the cooldown refuse a second command)
* ``services_adapter_safety.queue_power_off``  the queued command expires ``now + 600 s`` (elapsed, not a wall clock)
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill, mk_world
from tests.census.round11_mm_world_census_D04 import new_machine
from tests.census.round11_r5_world_census_D04 import freeze, tenants
from tests.census.scenarios_census_D04 import EDGE, key

IDLE = timedelta(minutes=10)
PROBES = ((-EDGE, False), (timedelta(0), True), (EDGE, True))


def _binding(tenant, since):
    from apps.devices.models import AdapterBinding, AdapterStatus, Device
    device = fill(Device, tenant.ctx, makerspace=tenant.space, status="active", kind="adapter",
                  public_key=uuid4().hex, key_fingerprint=uuid4().hex)
    machine = new_machine(tenant.space, "safe")[1]
    binding = fill(AdapterBinding, tenant.ctx, makerspace=tenant.space, device=device, machine=machine,
                   target_type="machine", capabilities=["control"], config={"auto_off_idle_minutes": 10})
    fill(AdapterStatus, tenant.ctx, binding=binding, makerspace=tenant.space, state="idle",
         payload={"idle_since": since.timestamp()}, observed_at=since, received_at=since)
    return AdapterBinding.objects.select_related("device", "status", "machine", "makerspace").get(pk=binding.pk)


def _each_probe(case, patch, run):
    end = case.bounds[1]
    for shift, expected in PROBES:
        own = tenants(mk_world(case))[0]
        binding = _binding(own, end - IDLE)
        freeze(patch, end + shift)
        run(binding, end + shift, expected)


def power_off(invoke, case, patch):
    def run(binding, at, expected):
        assert invoke(binding, at) is expected, (case.name, at)
    _each_probe(case, patch, run)


def sweep(invoke, case, patch):
    end = case.bounds[1]
    _binding(tenants(mk_world(case))[0], end - IDLE)  # ONE binding: a sweep that queues a power-off makes the next one a no-op
    for shift, auto_off in ((-EDGE, 0), (timedelta(0), 1), (EDGE, 0)):
        freeze(patch, end + shift)
        counts = invoke(now=end + shift)
        assert (counts["auto_off"], counts["skipped"]) == (auto_off, 0), (case.name, shift, counts)


def queue(invoke, case, patch):
    from apps.devices.models import AdapterCommand

    def run(binding, at, expected):
        assert invoke(binding, at, reason="census") is True, (case.name, at)
        command = AdapterCommand.objects.get(binding=binding)
        assert command.expires_at == at + timedelta(seconds=600), (case.name, at)
    _each_probe(case, patch, run)


_S = "devices.services_adapter_safety"
CASES = {key(_S, name): callable_case(key(_S, name), exercise) for name, exercise in (
    ("power_off_if_idle", power_off), ("sweep_safety", sweep), ("queue_power_off", queue))}
DATABASE_CASES = set(CASES)
