"""Control-plane operations (Django admin mounts): every method is concealed from a public peer before admission.

Generated from the live resolver: the operations that the four-write-method protocol census does not cover
(GET, TRACE). Same assertion as `test_protocols_census_D07` kind `control-host`: a typed plain 404 with no
Location/Allow, no domain write. Pinned cases are re-proven by every run; see inv_pins_D07.
"""
import pytest
from django.test import override_settings

from tests.census.adapters.d07_protocols import protocol_keys, protocol_path
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inv_open_sets_D07 import route_kind
from tests.census.inv_pins_D07 import case_id, select
from tests.census.inventory_census_D07 import answer, operations
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_control]


def eligible():
    covered = protocol_keys()
    return [op for op in operations(api_only=False) if route_kind(op) == "control" and op.key not in covered]


@pytest.mark.parametrize("op", [pytest.param(op, id=case_id(op)) for op in select("control", eligible(), case_id)])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_control_operation_is_concealed_from_public_peers(op, transport, object_world):
    client = object_world.clients[transport]
    path = protocol_path(op)
    with override_settings(CONTROL_PLANE_PROXY=False, CONTROL_PLANE_TUNNEL=False), no_domain_writes(route_name=op.bare_name):
        response = getattr(client, op.method.lower())(path, REMOTE_ADDR="203.0.113.25")
    assert answer(response) == (404, None), (op.key, response.status_code)
    assert response["Content-Type"] == "text/plain"
    assert response.content == b"Not found."
    assert response.has_header("Location") is False
    assert response.has_header("Allow") is False
