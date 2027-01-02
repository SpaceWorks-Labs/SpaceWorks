"""ALL signed adapter verbs, independently gated by every live parent, with retained domain rows."""
import pytest
from django.core.cache import cache

from apps.devices.integration_access import FEATURE_KEY, REQUIRED_MODULES
from apps.devices.route_registry import DEVICE_ROUTES
from apps.devices.route_registry_adapter import EXTRA, ROUTES as ADAPTER_ROUTES
from tests.devices.census_support_cx9_wp2r3b import adapter_body, rows, signed, target
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
OPERATIONS = sorted(key for key in DEVICE_ROUTES if key[0].startswith("devices:device-adapter-"))
KEYS = (*REQUIRED_MODULES, FEATURE_KEY)
assert len(OPERATIONS) * len(KEYS) <= 150


def test_signed_adapter_registry_does_not_leave_any_new_route_without_a_gate_case():
    assert set(OPERATIONS) == {(name, method) for name, (method, _) in ADAPTER_ROUTES.items()} | set(EXTRA)


@pytest.mark.parametrize("key", KEYS)
def test_every_signed_verb_refuses_each_independent_parent_without_domain_writes(key):
    case = adapter_case("r3b-all-adapter-gates")
    space = case["space"]
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(space, field))
    setattr(space, field, [value for value in original if value != key])
    space.save(update_fields=[field])
    cache.clear()
    before = rows()
    for operation in OPERATIONS:
        body = adapter_body(operation)
        url = target(operation)
        if operation[0].endswith("access-cache"):
            url += "?binding_id=" + str(case["binding_id"])
        elif operation[0].endswith("time"):
            url += "?nonce=abcdefghijklmnop"
        elif operation[0].endswith("media-recording"):
            body = {"content_type": "video/webm", "size_bytes": 123}
        with no_domain_writes():
            response = signed(case, operation, body, url=url)
        expected = (404, "module_disabled") if key == "devices" else (404, "not_found")
        assert response_pair(response) == expected, (operation, key, response.data)
        if key == "devices":
            assert response.data["module"] == "devices"
    assert rows() == before
    setattr(space, field, original)
    space.save(update_fields=[field])
    cache.clear()
    assert rows() == before
    # A real read proves the same enrolled device and binding are usable after restoring EACH parent.
    response = case["sim"].get("bindings")
    assert response_pair(response) == (200, None)
    assert [row["id"] for row in response.data["bindings"]] == [case["binding_id"]]
    assert rows() == before
