"""Seeded object switch contracts, shard 2/3; browser and real native staff grants."""
import pytest

from tests.modules.switch_matrix_object_contracts import case_id, object_cases
from tests.modules.switch_matrix_object_helpers import run_object_case

pytestmark = pytest.mark.django_db
CASES = object_cases(1)
assert len(CASES) <= 150


@pytest.mark.parametrize("case", CASES, ids=[case_id(case) for case in CASES])
def test_object_switch_off_is_inert_and_on_restores_the_same_object(case):
    run_object_case(case)
