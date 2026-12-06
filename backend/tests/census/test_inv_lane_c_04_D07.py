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
from tests.census import test_role_matrix_census_D07 as matrix  # 1290 sweep: enroll the role cases in the committed fixture while keeping the inventory mark on the slot probe; backend/apps/encryption/tenant_preparation.py:64-68

pytestmark = pytest.mark.area_tenancy  # 1290 sweep: enroll the role cases in the committed fixture while keeping the inventory mark on the slot probe; backend/apps/encryption/tenant_preparation.py:64-68


@pytest.mark.inv_lane_c  # 1290 sweep: enroll the role cases in the committed fixture while keeping the inventory mark on the slot probe; backend/apps/encryption/tenant_preparation.py:64-68
@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("op,converter,selector,model,kind", cases(True))
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_lane_c_committed_slot_has_real_foreign_and_missing_probes(op, converter, selector, model, kind, transport, committed_world):
    home, away = worlds(committed_world)
    run_probe(op, converter, selector, model, kind, transport, home, away, committed_world.clients[transport], committed=True)


@pytest.mark.django_db(transaction=True)  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
@pytest.mark.area_auth  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
@pytest.mark.parametrize("op", [matrix.role_case(op) for op in matrix.matrix_operations()  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
                                if matrix.needs_committed_matrix(op)])  # 1290 sweep: keep booking website assets in the same autocommit role matrix; backend/apps/bookings/services_website_assets.py:16-35 and backend/apps/makerspaces/resource_clone.py:127-143
@pytest.mark.parametrize("transport", ["browser", "native"])  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
def test_every_role_gets_the_outcome_the_action_matrix_decides(op, committed_world, settings, transport):  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
    world = matrix.build_role_matrix_world(committed_world)  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
    matrix.assert_role_matrix(op, world, settings, transport, committed=True)  # 1290 sweep: run the same payout role cases in the committed encryption-on fixture; backend/apps/encryption/tenant_preparation.py:64-68
