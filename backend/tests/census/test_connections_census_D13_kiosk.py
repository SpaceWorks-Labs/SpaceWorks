"""Registry-driven kiosk reads: every operation's actual switch consumer runs."""
import pytest

from apps.hardware_requests.kiosk_command_policy import OPERATIONS, EVIDENCE_PREPARE, capabilities_live
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import CORE, app_rows, world

pytestmark = [pytest.mark.django_db, pytest.mark.area_guest_handover, pytest.mark.area_devices]
OPERATIONS_ALL = (*OPERATIONS.values(), EVIDENCE_PREPARE)
CASES = [(operation, upstream) for operation in OPERATIONS_ALL
         for upstream in (*operation.modules, *("feature:" + key for key in operation.features))
         if upstream not in {"request_workflow"}]


@pytest.mark.parametrize("operation,upstream", CASES, ids=[op.kind + ">" + key for op, key in CASES])
def test_kiosk_registry_switch_is_read_by_the_real_operation_policy(operation, upstream):
    space = world("d13-kiosk-policy", set(operation.modules), features=set(operation.features))
    before = app_rows("hardware_requests")
    def read():
        space.refresh_from_db()
        return capabilities_live(space, operation)
    reader_cycle(space, upstream, read, expected_on=True, expected_off=upstream in CORE,
        readers={("apps/hardware_requests/kiosk_command_policy.py", "capabilities_live")})
    assert app_rows("hardware_requests") == before
