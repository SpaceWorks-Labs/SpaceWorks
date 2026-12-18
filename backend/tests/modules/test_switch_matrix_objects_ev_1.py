"""CX11A browser/native seeded-object switch cases, shard 2/6."""
import pytest

from tests.modules.switch_matrix_object_contracts_events import case_id, object_cases
from tests.modules.test_switch_matrix_objects_ev_support import run_case

pytestmark = pytest.mark.django_db
CASES = object_cases(1)
assert len(CASES) <= 150


@pytest.mark.parametrize("case", CASES, ids=[case_id(case) for case in CASES])
def test_event_member_object_off_is_inert_and_on_restores_retained_writes(case):
    run_case(case)
