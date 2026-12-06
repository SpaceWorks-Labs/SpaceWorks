"""Service-backed mounts proven by the service-effect executor (member/outsider/anonymous worlds)."""
import pytest

from tests.census.fixtures_census_D02 import no_network, seed_context  # noqa: F401
from tests.census.generated_execution_census_D09 import execute
from tests.census.generated_service_effects_census_D09 import EFFECTS
from tests.census.input_inventory_census_D09 import operations
from tests.census.test_service_exec_mounts_census_D09 import OPEN_RECURSION

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_api_contract]


def declared():
    live = {f"{op.view_key}|{op.method}": op for op in operations()}
    assert set(EFFECTS) <= set(live), sorted(set(EFFECTS) - set(live))
    return tuple(live[key] for key in EFFECTS)


def test_every_declared_service_effect_is_proven_in_both_clients(record_property):
    candidates = declared()
    with seed_context(transactional=True):
        proven, gaps = execute(candidates, record_property)
    # The two named recursion gaps are pinned in OPEN_RECURSION (finite-invocation proof still owed).
    assert {op.key for op in candidates} - set(OPEN_RECURSION) == set(proven), gaps
    assert {key: gap.get("missing_fact", gap) for key, gap in gaps.items()} == OPEN_RECURSION
