"""Inventory and Machines expose only their own loan and procurement records."""

import pytest
from django.urls import reverse

from apps.hardware_requests.models import HardwareRequest
from apps.inventory.models import InventoryProduct
from apps.machines.models import Machine, MachineConsumable, MachineType
from apps.procurement.models import ToBuyItem
from tests.modules.family_helpers import account, client, family_space

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("inventory_on", [False, True])
@pytest.mark.parametrize("machines_on", [False, True])
def test_loans_and_machine_consumables_and_procurement_follow_their_own_area(inventory_on, machines_on):
    modules = ["member_accounts", "machines"] if machines_on else ["member_accounts"]
    space = family_space("mm2-inv-machine", *modules, loans=inventory_on)
    space.enabled_features = sorted(set(space.enabled_features) | {
        "inventory.consumables", "inventory.tobuy", "machines.tobuy",
    })
    space.save(update_fields=["enabled_features"])
    staff = account("mm2-inv-machine-manager", staff=True)
    borrower = account("mm2-inv-machine-borrower")
    product = InventoryProduct.objects.create(
        makerspace=space, name="Lending wrench", total_quantity=3, available_quantity=3, is_public=True,
    )
    kind = MachineType.objects.create(makerspace=space, slug="mm2-cutter", name="Cutter")
    machine = Machine.objects.create(makerspace=space, machine_type=kind, name="Cutter")
    supplies = MachineConsumable.objects.create(
        machine=machine, label="Cutting stock", measurement="grams", remaining=500,
    )
    items = [ToBuyItem.objects.create(makerspace=space, kind=key, name=name, created_by=staff) for key, name in (
        ("hardware", "Wrenches"), ("printing", "Cutting stock"),
    )]

    submit = reverse("hardware_requests:request-submit", args=[space.slug])
    response = client(borrower).post(submit, {
        "requested_for": "Workshop loan", "items": [{"product_id": product.pk, "quantity": 1}],
    }, format="json")
    requests = HardwareRequest.objects.filter(makerspace=space)
    if inventory_on:
        assert response.status_code == 201, response.data
        assert requests.get().status == "pending_approval"
    else:
        assert (response.status_code, response.data["code"], response.data["feature"]) == (
            404, "feature_disabled", "loans.enabled",
        )
        assert not requests.exists()

    api = client(staff)
    response = api.get(reverse("admin-machine-consumables", args=[machine.pk]))
    if machines_on:
        assert response.status_code == 200, response.data
        assert [row["id"] for row in response.data] == [supplies.pk]
    else:
        assert (response.status_code, response.data["code"]) == (404, "module_disabled")

    response = api.get(reverse("procurement:to-buy-list", args=[space.pk]))
    expected = {item.pk for item, on in zip(items, (inventory_on, machines_on)) if on}
    if expected:
        assert response.status_code == 200, response.data
        assert {row["id"] for row in response.data} == expected
    else:
        assert (response.status_code, response.data["code"]) == (404, "capability_disabled")
    assert set(ToBuyItem.objects.filter(makerspace=space).values_list("pk", flat=True)) == {
        item.pk for item in items
    }
    supplies.refresh_from_db()
    product.refresh_from_db()
    assert (supplies.remaining, product.available_quantity) == (500, 3)
