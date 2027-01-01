"""Round 42 shard 09: which waiting adapter commands may still be fetched (their time to live and a live lease).
"""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, row, table
from tests.census.scenarios_census_D04 import EDGE


def _commands(case, patch, module, **fields):
    device = NS(pk=2, key_version=1)
    rows = [row(i, device=device, device_key_version=1, binding=NS(enabled=True), expires_at=case.now + step,
                created_at=case.now - timedelta(minutes=9) + timedelta(seconds=i), capability="control",
                command="pause", params={}, **fields) for i, step in enumerate(STEPS, 1)]
    table(patch, module.AdapterCommand, *rows)
    return device, rows


def fetchable_rows(invoke, case, patch):
    from apps.devices import command_fetch as module
    from apps.devices import services_adapter_commands as commands
    device, _ = _commands(case, patch, module, status=commands.Status.QUEUED)
    assert [r.pk for r in invoke(device, case.now)] == [3], case.name  # strictly before the time to live ends
    assert commands._next_queued(device, case.now).pk == 3, case.name  # and so the next command handed out


def still_waiting(invoke, case, patch):
    from apps.devices import command_fetch as module
    from apps.devices import services_adapter_commands as commands
    patch.setattr(module, "reachable", lambda *a: True)
    patch.setattr(commands, "_undeliverable", lambda *a: "attempts_exhausted")
    leased = module.AdapterCommand.Status.LEASED
    device, rows = _commands(case, patch, module, status=leased, lease_expires_at=case.now + EDGE)
    binding = NS(device=device)
    assert [invoke(binding, r, case.now) for r in rows] == [False, False, True], case.name
    for step, held in zip(STEPS, (False, False, True)):  # a lease holds it strictly until it ends
        rows[2].lease_expires_at = case.now + step
        assert invoke(binding, rows[2], case.now) is held, (case.name, step)


CASES = dict((
    case_of("devices.command_fetch", "fetch_rows", fetchable_rows),
    case_of("devices.command_fetch", "still_fetchable", still_waiting),
))
