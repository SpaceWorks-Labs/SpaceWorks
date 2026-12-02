"""First half of ALL mounted signed operations: six exact, no-write identity refusals."""
import pytest

from apps.devices.checks import discover_device_routes, registry_errors
from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from tests.devices.census_support_cx9_wp2r3b import AUTH_FAILURES, ROUTES, prove_signed_refusals

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
SIGNED = sorted(key for key, entry in DEVICE_ROUTES.items() if entry.auth_mode == DEVICE_SIGNATURE)
CASES = SIGNED[:(len(SIGNED) + 1) // 2]
assert CASES and len(CASES) * len(AUTH_FAILURES) <= 150


def test_every_mounted_signed_operation_has_the_exact_registered_authentication_policy():
    discovered = discover_device_routes()
    assert registry_errors(discovered) == []
    assert set(discovered) == set(DEVICE_ROUTES)
    assert set(SIGNED) <= set(ROUTES)


@pytest.mark.parametrize("failure", AUTH_FAILURES)
def test_each_signed_operation_refuses_invalid_identity_without_any_nonce_or_domain_change(failure):
    prove_signed_refusals(CASES, failure)
