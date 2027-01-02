"""A write fence is disclosed only after the request passes its live module checks."""
import pytest
from django.urls import reverse

from apps.accounts.models import User
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.machines.models import MachineType
from apps.space_controls.services_access import lift_read_only, set_read_only
from tests.census.inventory_census_D07 import MISSING, answer, clients_for
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_platform]
AUTHORITY = "apps/tenant_migration/http_tenant_authority"
CASES = (
    (AUTHORITY + ".py", "_asset_edit", "public_inventory", "admin-inventory-asset-detail", "patch"),
    (AUTHORITY + ".py", "_asset_edit", "asset_units", "admin-inventory-asset-detail", "patch"),
    (AUTHORITY + ".py", "_asset_retire", "public_inventory", "admin-inventory-asset-retire", "post"),
    (AUTHORITY + ".py", "_asset_retire", "asset_units", "admin-inventory-asset-retire", "post"),
    (AUTHORITY + ".py", "_inventory_edit", "public_inventory", "admin-inventory-adjust-quantity", "post"),
    (AUTHORITY + "_machines.py", "_type_write", "machines", "admin-machine-type-detail", "patch"),
)
LOCKED = (423, "space_read_only")
MISSING_TARGET = (404, "not_found")


def read_only_probe(sender, url, absent, body):
    response = sender(url, body, format="json")
    missing = sender(absent, body, format="json")
    assert answer(missing) == MISSING_TARGET, missing.data
    if response.status_code == 404:
        assert response.data == missing.data
    return answer(response)


@pytest.mark.parametrize("path,reader,upstream,route,method", CASES, ids=[
    f"{reader}-{upstream}" for _, reader, upstream, _, _ in CASES
])
def test_locked_inventory_and_machine_writes_hide_the_fence_when_the_module_is_off(
        path, reader, upstream, route, method):
    space = world("d13-locked-settings", {"asset_units", "machines"})
    manager = staff_account(space, "d13-locked-settings-manager", "space_manager")
    root = User.objects.get(username="d13-settings-root")
    sender = getattr(clients_for(manager, space)["browser"], method)
    bulk = make_product(space, "Retained bulk stock")
    individual = make_product(space, "Retained individual stock", tracking_mode="individual",
                              total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=individual, asset_tag="D13-FENCE")
    machine_type = MachineType.objects.create(makerspace=space, slug="d13-fence-type", name="Retained machine type")
    pk, body = {
        "admin-inventory-asset-detail": (asset.pk, {"notes": "Counted"}),
        "admin-inventory-asset-retire": (asset.pk, {}),
        "admin-inventory-adjust-quantity": (bulk.pk, {"delta_available": 1, "reason": "Found one unit"}),
        "admin-machine-type-detail": (machine_type.pk, {"name": "Updated machine type"}),
    }[route]
    # The machine-type detail route is mounted under its makerspace; the inventory routes are not.
    scope = [space.pk] if route == "admin-machine-type-detail" else []
    url = reverse(route, args=[*scope, pk])
    absent = reverse(route, args=[*scope, MISSING])

    def fenced_call():
        set_read_only(root, space.pk, "D13 admission proof")
        try:
            return read_only_probe(sender, url, absent, body)
        finally:
            lift_read_only(root, space.pk)

    reader_cycle(
        space, upstream, fenced_call, expected_on=LOCKED, expected_off=MISSING_TARGET, readers={(path, reader)},
        retained=(InventoryProduct.objects.filter(makerspace=space), InventoryAsset.objects.filter(pk=asset.pk),
                  MachineType.objects.filter(pk=machine_type.pk)),
    )
