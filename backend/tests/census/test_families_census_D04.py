"""Guards for the generated D04 family proofs (round 3, wave 630). Static, no database."""
import pytest

from tests.census.adapters import d04_delegation as delegation
from tests.census.adapters.d04_claims import CASES as CLAIM_CASES
from tests.census.adapters.d04_sweep import SWEEPS, SOURCE_OPERATORS
from tests.census.registry_census_D04 import (
    BEHAVIOR_EXEMPTIONS, CASES, DERIVED, STATIC_CASES, all_gap_rows, proof_gaps,
)

pytestmark = [pytest.mark.area_platform]


def test_every_persisted_world_member_is_credited_by_its_own_proof():
    for operation in (*CLAIM_CASES, *(sweep.operation for sweep in SWEEPS)):
        assert operation in DERIVED, operation
    assert set(SOURCE_OPERATORS) == {sweep.operation for sweep in SWEEPS}


def test_derived_credit_never_overlaps_static_cases_or_exemptions():
    assert not set(DERIVED) & (set(STATIC_CASES) | set(BEHAVIOR_EXEMPTIONS))
    assert set(DERIVED) <= set(all_gap_rows()), "a derived row must come from a reviewed gap row"
    assert not set(DERIVED) & set(proof_gaps())
    assert set(DERIVED) <= set(CASES)


def test_wrappers_are_credited_only_through_a_credited_or_non_temporal_target():
    taken = set(CASES)
    for operation in DERIVED:
        if operation.startswith("beat::") or operation in CLAIM_CASES:
            continue
        found = delegation.thin_wrapper(operation)
        if found is None:
            assert operation in {sweep.operation for sweep in SWEEPS}, operation
            continue
        assert found.target in taken or found.target not in {key for key in all_gap_rows()} | taken, operation


def test_beat_references_are_credited_only_when_their_task_function_is():
    for operation in DERIVED:
        if operation.startswith("beat::"):
            function = delegation.beat_function(operation.removeprefix("beat::"))
            assert function in CASES, operation


@pytest.mark.parametrize("operation", (
    "apps/hardware_requests/tasks_loans.py::sweep_loan_pickups_task",   # two service calls plus a branch
    "apps/operations/tasks_reminders.py::run_reminder_sweep_task",      # two statements
    "apps/accounts/tasks.py::expire_pii_access_windows_task",           # forwards a module constant: allowed
))
def test_wrapper_shape_is_recognised_from_source(operation):
    found = delegation.thin_wrapper(operation)
    assert (found is not None) is operation.endswith("expire_pii_access_windows_task")
