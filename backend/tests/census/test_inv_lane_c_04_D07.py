"""Lane C committed-world slot probe: event payout / payee routes under the real encryption service (decision 1084(5)).

The same built-state differential probe as test_inv_lane_c_02_D07 (`run_probe`, committed=True), in the COMMITTED encryption-on world
of lane B's test_inv_lane_b_02_D07 (tenant PII keys are minted through the real service; the product refuses key preparation inside an
open transaction). Function-scoped; the database is flushed after each case. Own module: a transactional flush may not share a module
with the module-scoped rolled-back object world.
"""
import pytest

from tests.census.inv_probe_D07 import worlds
from tests.census.test_inv_lane_b_02_D07 import committed_world  # noqa: F401  (fixture)
from tests.census.test_inv_lane_c_02_D07 import cases, run_probe

pytestmark = [pytest.mark.area_tenancy, pytest.mark.inv_lane_c]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,selector,model,kind", cases(True))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_c_committed_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, committed_world):
    home, away = worlds(committed_world)
    run_probe(op, converter, selector, model, kind, transport, home, away, committed_world.clients[transport], committed=True)
