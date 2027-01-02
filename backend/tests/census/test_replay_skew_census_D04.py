"""The kiosk's device-clock allowance (efe11a9ea): queued work counts as made five minutes before the device's time,
never before its shift began, and only a return recorded strictly later was recorded meanwhile.

A plain test, not a registered case: the time scanner does not read a subtraction of a named constant as an operation.
"""
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from tests.census.round11_r40a_00_census_D04 import STEPS, row, table
from tests.census.scenarios_census_D04 import SCENARIOS

SKEW = timedelta(minutes=5)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.name)
def test_device_clock_allowance(scenario, monkeypatch):
    from apps.hardware_requests import replay_meanwhile as module

    command = NS(operator_lease_id=1, client_created_at=scenario.now, makerspace_id=1, station_id=1,
                 station_session_id=1, aggregate_id="a")
    for shift_began, made in ((None, scenario.now - SKEW), (scenario.now - timedelta(hours=1), scenario.now - SKEW),
                              (scenario.now - timedelta(minutes=2), scenario.now - timedelta(minutes=2))):
        leases = [] if shift_began is None else [row(1, issued_at=shift_began)]
        table(monkeypatch, module.StationOperatorLease, *leases)
        assert module.made_at(command) == made, scenario.name
        events = [row(i, makerspace_id=1, request_id=2, created_at=made + step) for i, step in enumerate(STEPS, 1)]
        table(monkeypatch, module.ReturnEvent, *events)
        monkeypatch.setattr(module, "_own_chain", lambda command, field: [])
        assert [r.pk for r in module.returns_meanwhile(command, 2)] == [3], scenario.name
