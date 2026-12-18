"""PUT/PATCH/DELETE variants of reviewed module and capability surfaces (shard 1/8)."""
import pytest
from tests.modules.switch_matrix_helpers import run_variant_case, variant_cases

pytestmark = pytest.mark.django_db
CASES = variant_cases()[0::8]
assert len(CASES) <= 150, "increase the number of method shards"


@pytest.mark.parametrize("case", CASES, ids=lambda case: f"{case[0]}:{case[1]}:{case[2]}")
def test_mutating_method_refuses_off_and_restores_on_without_writes(case):
    run_variant_case(case)
