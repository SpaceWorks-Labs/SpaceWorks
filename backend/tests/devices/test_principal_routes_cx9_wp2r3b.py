"""A valid device signature never becomes a person, staff role or job-owner credential."""
import pytest
from rest_framework.test import APIClient

from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from tests.devices.census_support_cx9_wp2r3b import ROUTES, rows, signed, target
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes
from tests.parity_0120.adapter_api.adapter_case import adapter_case

pytestmark = [pytest.mark.django_db, pytest.mark.area_devices]
PEOPLE = sorted(key for key in ROUTES if key[0].startswith(("devices:admin-", "devices:member-")))
SIGNED = sorted(key for key, entry in DEVICE_ROUTES.items() if entry.auth_mode == DEVICE_SIGNATURE)
assert PEOPLE and len(PEOPLE) <= 150
assert set(ROUTES) == set(PEOPLE) | set(DEVICE_ROUTES), "New principal surface needs an explicit census partition"


def test_device_proof_is_refused_on_every_staff_and_owner_operation():
    case = adapter_case("r3b-device-person")
    before = rows(nonces=True)
    for operation in PEOPLE:
        with no_domain_writes():
            response = signed(case, operation)
        assert response_pair(response) == (401, "not_authenticated"), (operation, response.data)
    assert rows(nonces=True) == before


def test_a_real_person_bearer_token_never_authenticates_any_signed_device_operation():
    from tests.modules.switch_matrix_object_helpers import client_for
    case = adapter_case("r3b-person-device")
    client = client_for(case["manager"], case["space"], True)
    assert isinstance(client, APIClient)
    assert client._credentials["HTTP_AUTHORIZATION"].startswith("Bearer ")
    before = rows(nonces=True)
    for operation in SIGNED:
        response = client.generic(operation[1], target(operation), b"{}", content_type="application/json")
        assert response_pair(response) == (401, "not_authenticated"), (operation, response.data)
    assert rows(nonces=True) == before
