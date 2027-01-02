"""Reuse D09's complete scalar constructor and persistence/readback contract."""
import pytest

from tests.census.adapters.d09_crud import contract, family_operations, run
from tests.census.completion_worlds_census_D11 import completion_seed, completion_world  # noqa: F401
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.events.conftest import event_test_host  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit, pytest.mark.area_inventory]


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_scalar_family_has_persisted_audited_success_and_exact_invalid_refusal(transport, completion_world):
    mounts = family_operations()
    assert mounts, "The scalar family lost all mounted writes"
    for operation in mounts:
        schema, _status, _action = contract(operation)
        assert "name" in schema().fields
        run(operation, completion_world, transport)
        run(operation, completion_world, transport, {"name": {}}, errors={"name": ["invalid"]})
