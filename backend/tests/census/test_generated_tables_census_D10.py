"""Exhaust every source-proven table, including same-state and invalid targets."""
from itertools import product

import pytest

from tests.census.discovery_census_D10 import choices
from tests.census.generated_tables_census_D10 import inventory

pytestmark = [pytest.mark.area_api_contract, pytest.mark.area_platform]


def parameters():
    for key, plan in sorted(inventory()[0].items()):
        states = choices(plan.model, plan.field)
        for source, target in product(states, (*states, "__census_invalid_state__")):
            yield pytest.param(plan, source, target, id=f"{key}:{source}->{target}")


@pytest.mark.parametrize("plan,source,target", list(parameters()))
def test_every_source_proven_table_pair(plan, source, target):
    # This helper's entire source has no persistence call. A real unsaved model
    # exercises descriptors without inventing historical persisted provenance.
    row = plan.model(**{plan.field: source})
    before = dict(vars(row))
    before_state = dict(vars(row._state))
    if (source, target) not in plan.edges:
        with pytest.raises(plan.error) as failure:
            plan.function(row, target)
        error = failure.value
        assert (error.status_code, str(error.detail["code"])) == (409, "invalid_transition")
        assert {name: str(value) for name, value in error.detail.items()} == {
            "detail": str(plan.error.default_detail), "code": "invalid_transition"}
        assert vars(row) == before
        assert vars(row._state) == before_state
    else:
        assert plan.function(row, target) is None
        assert vars(row) == {**before, plan.field: target}
        assert vars(row._state) == before_state
        after = dict(vars(row))
        if (target, target) in plan.edges:
            assert plan.function(row, target) is None
        else:
            with pytest.raises(plan.error) as replay:
                plan.function(row, target)
            assert (replay.value.status_code, str(replay.value.detail["code"])) == (409, "invalid_transition")
        assert vars(row) == after
