"""Replace three weak citation-only edges with switched, retained, exact witnesses."""
import pytest
from django.urls import reverse

from apps.inventory.models import InventoryProduct
from apps.warranty.models import Warranty, WarrantyDocument
from tests.return_helpers import authenticated_client, make_product
from tests.organizations.test_org_warranty_reach import _hosts, _org_editor
from tests.census.creator_observations_census_D01 import snapshot
from tests.census.switches_census_D13 import set_feature, world
from tests.census.read_sites_census_D13 import observed
from tests.census.links_census_D13 import source_reads

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_organizations,
              pytest.mark.area_machines]


def test_machine_consumables_keep_the_exact_seeded_row_across_inventory_master_off():
    from apps.accounts.models import User
    space = world("d13-consumable-independence", {"machines"}, features={"inventory.consumables"})
    product = make_product(space, name="D13 retained machine supply", is_consumable=True)
    actor = User.objects.get(username="d13-settings-root")
    client = authenticated_client(actor)
    url = f"/api/v1/admin/makerspace/{space.pk}/consumables"
    kept = snapshot((InventoryProduct.objects.filter(pk=product.pk),))
    expected = {'count': 1, 'next': None, 'previous': None, 'results': [{
        'source': 'item', 'id': product.pk, 'name': 'D13 retained machine supply',
        'machine_id': None, 'machine_name': '', 'unit': 'count', 'remaining': '10',
        'threshold': None, 'status': 'ok', 'open_to_buy_id': None}]}
    for phase in ("on", "off", "restored"):
        if phase != "on":
            set_feature(space, "loans.enabled", on=phase == "restored")
        response = client.get(url)
        assert response.status_code == 200, response.content
        # The response contract is a paginated list; identity/quantity are independent seeded values.
        assert [(row["id"], row["name"], row["remaining"]) for row in response.data["results"]] == [
            (product.pk, "D13 retained machine supply", "10")]
        assert response.data == expected
        assert snapshot((InventoryProduct.objects.filter(pk=product.pk),)) == kept


def test_organization_asset_warranty_survives_the_machine_warranty_switch_without_widening_reach():
    from apps.accounts.models import User
    space = world("d13-org-warranty", {"machines", "asset_units"},
                  features={"machines.warranty", "inventory.warranty"})
    actor = _org_editor("d13-org-warranty", space)
    asset, machine, asset_warranty, machine_warranty, asset_doc, machine_doc = _hosts(space, "d13-org-warranty")
    client = authenticated_client(actor)
    manager = authenticated_client(User.objects.get(username="d13-settings-root"))
    from tests.accounts.account_factories import make_staff
    # Staff standing without machine authority: only this actor reaches the `before=` hook line of `_machine`.
    technician = authenticated_client(make_staff(space, username="d13-warranty-tech", role_slug="technician"))
    path = reverse("admin-machine-warranty", args=[machine.pk])
    kept = snapshot((Warranty.objects.filter(makerspace=space),
                     WarrantyDocument.objects.filter(warranty__makerspace=space)))
    required = {(path, line) for path, function, line, kind, key in source_reads()[0]
                if (path, function, kind, key) == (
                    "apps/warranty/views.py", "MachineWarrantyView._machine", "feature", "machines.warranty")}
    assert required
    for phase in ("on", "off", "restored"):
        if phase != "on":
            set_feature(space, "machines.warranty", on=phase == "restored")
        response = client.get(reverse("admin-asset-warranty", args=[asset.pk]))
        assert (response.status_code, response.data["id"], response.data["host_id"], response.data["host_kind"]) == (
            200, asset_warranty.pk, asset.pk, "asset")
        assert [(row["id"], row["original_filename"]) for row in response.data["documents"]] == [(asset_doc.pk, "asset.pdf")]
        denied = client.get(path)
        assert (denied.status_code, str(denied.data["code"])) == (404, "not_found")
        machine_response, executed = observed(lambda: manager.get(path))
        _, executed_staff = observed(lambda: technician.get(path))
        assert required <= (executed | executed_staff)
        if phase == "off":
            assert (machine_response.status_code, str(machine_response.data["code"])) == (404, "capability_disabled")
        else:
            assert (machine_response.status_code, machine_response.data["id"], machine_response.data["host_id"]) == (
                200, machine_warranty.pk, machine.pk)
            assert [row["id"] for row in machine_response.data["documents"]] == [machine_doc.pk]
        assert snapshot((Warranty.objects.filter(makerspace=space),
                         WarrantyDocument.objects.filter(warranty__makerspace=space))) == kept
