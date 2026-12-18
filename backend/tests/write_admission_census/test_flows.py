"""Check flow-backed requests with one reusable world per route family."""

import pytest

from tests.write_admission_census.catalog import generated_cases
from tests.write_admission_census.flow_builders import (
    admission_booking_world as admission_booking_world,
    admission_machine_world as admission_machine_world,
    prepare_booking,
    prepare_machine,
)
from tests.write_admission_census.race import STATES, assert_admission


pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.area_tenant_migration]


@pytest.mark.parametrize("state,code", STATES)
@pytest.mark.parametrize("case", [
    pytest.param(case, id=f"{case.family}-{key[0]}-{key[1]}")
    for key, case in sorted(generated_cases().items()) if case.source == "booking flow"
])
def test_booking_flow_write_admission_race(case, state, code, monkeypatch, admission_booking_world):
    command = prepare_booking(case.operation, admission_booking_world, monkeypatch)
    assert_admission(command, state, code, monkeypatch)


@pytest.mark.parametrize("state,code", STATES)
@pytest.mark.parametrize("case", [
    pytest.param(case, id=f"{case.family}-{key[0]}-{key[1]}")
    for key, case in sorted(generated_cases().items()) if case.source == "member machine flow"
])
def test_machine_flow_write_admission_race(case, state, code, monkeypatch, admission_machine_world):
    command = prepare_machine(case.operation, admission_machine_world)
    assert_admission(command, state, code, monkeypatch)
