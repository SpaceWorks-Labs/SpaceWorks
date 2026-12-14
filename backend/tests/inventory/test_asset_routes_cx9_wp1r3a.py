"""Real resolver methods x unit roles/statuses, plus strict own-module regressions."""
import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.inventory.models import InventoryAsset
from apps.makerspaces.role_catalog import ROLE_CATALOG
from tests.fixed_roles.helpers import staff_account
from tests.hardware_requests.test_cross_audit_roles_cx9_wp1 import role_client
from tests.modules.switch_matrix_object_helpers import object_world, response_pair, rolled_back
from tests.modules.test_switch_matrix_objects_rest_support import no_domain_writes, switch
from tests.operations.census_support_cx9_wp1r3a import assert_cases, audit_delta, operations
from tests.operations.route_support_cx11b_g4 import outsider, send, snapshot
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]
LIVE = (*operations("apps.admin_api.views_assets"),
        *operations("apps.admin_api.views_qr_history", classes=("AssetQrHistoryView",)),
        *operations("apps.operations.views_qr_batches", classes=("AssetGenerateView", "AssetQrView")))
CASES = {("admin-inventory-assets", "GET"): "list", ("admin-inventory-asset-detail", "PATCH"): "patch",
         ("admin-inventory-asset-fix-status", "POST"): "fix", ("admin-inventory-asset-qr-history", "GET"): "history",
         ("admin-inventory-asset-retire", "POST"): "retire",
         ("asset-generate", "POST"): "generate", ("asset-qr", "POST"): "qr"}


def seeded(native):
    space, client, _ = object_world(native)
    product = make_product(space, tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="UNIT-工具")
    return space, client, product, asset


def command(name, product, asset):
    pk = product.pk if name in {"admin-inventory-assets", "asset-generate"} else asset.pk
    body = {"notes": "Checked 工具"} if name == "admin-inventory-asset-detail" else (
        {"action": "shelve"} if name.endswith("fix-status") else {"count": 1} if name == "asset-generate" else {})
    return reverse(name, args=[pk]), body


def check(name, response, space, product, asset):
    stored = InventoryAsset.objects.get(pk=asset.pk)
    product.refresh_from_db()
    if name == "admin-inventory-assets":
        assert [row["id"] for row in response.data["results"]] == [asset.pk]
    elif name == "admin-inventory-asset-detail":
        assert (response.data["id"], stored.notes) == (asset.pk, "Checked 工具")
    elif name.endswith("fix-status"):
        assert (response.data["status"], stored.status) == ("maintenance", "maintenance")
        assert (product.available_quantity, product.needs_fix_quantity, product.total_quantity) == (0, 1, 1)
    elif name.endswith("-retire"):
        assert (response.data["status"], stored.status) == ("retired", "retired")
        assert (product.available_quantity, product.total_quantity) == (0, 0)
    elif name.endswith("qr-history"):
        assert response.data == {"asset": asset.pk, "scans": []}
    else:
        qr = QrCode.objects.get(makerspace=space, target_type="asset", target_id=asset.pk)
        data = response.data["assets"][0]["qr"] if name == "asset-generate" else response.data
        assert (data["id"], qr.status) == (qr.pk, "active")
        if name == "asset-generate":
            assert [row["id"] for row in response.data["assets"]] == [asset.pk]
        assert InventoryAsset.objects.filter(product=product).count() == 1
        assert (product.available_quantity, product.total_quantity) == (1, 1)


def test_all_unit_methods_are_in_the_census():
    assert_cases(LIVE, CASES)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_every_unit_method_for_every_registered_role(native):
    assert_cases(LIVE, CASES)
    space, _, product, asset = seeded(native)
    for role in ROLE_CATALOG:
        actor = staff_account(space, "r3a-asset-" + role.slug, role.slug)
        client = role_client(actor, space, native, role.slug == "member")
        for name, method in LIVE:
            with rolled_back():
                url, body = command(name, product, asset)
                allowed = role.slug in {"space_manager", "inventory_manager"} or role.slug == "handover" and method == "GET"
                before, audits = snapshot(), AuditLog.objects.count()
                if not allowed:
                    with no_domain_writes():
                        response = send(client, method, url, body)
                    # Local staff without the action receive 403 (593); only a
                    # browser community member lacks staff standing and is concealed.
                    expected = (404, "not_found") if role.slug == "member" and not native else (403, "permission_denied")
                    assert response_pair(response) == expected, (role.slug, name, method, native)
                    assert snapshot() == before
                    continue
                response = send(client, method, url, body)
                assert response_pair(response) == (201 if name in {"asset-generate", "asset-qr"} else 200, None)
                check(name, response, space, product, asset)
                actions = {"admin-inventory-asset-detail": "inventory.asset_updated",
                           "admin-inventory-asset-fix-status": "inventory.asset_needs_fix_shelve",
                           "admin-inventory-asset-retire": "inventory.asset_retired",
                           "asset-generate": "asset_units.generated", "asset-qr": "qr.asset_created"}
                assert audit_delta(audits) == ([actions[name]] if name in actions else [])
                if method == "GET":
                    assert snapshot() == before


MODULE_CASES = [pytest.param(name, method) for name, method in LIVE]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("name,method", MODULE_CASES)
def test_every_unit_route_honors_asset_units_off_then_restores_the_same_unit(native, name, method):
    assert_cases(LIVE, CASES)
    space, client, product, asset = seeded(native)
    url, body = command(name, product, asset)
    original = switch(space, "asset_units")
    before = snapshot()
    with no_domain_writes():
        response = send(client, method, url, body)
    assert response_pair(response) == (404, "module_disabled")
    assert response.data["module"] == "asset_units"
    assert snapshot() == before
    switch(space, "asset_units", original=original)
    response = send(client, method, url, body)
    assert response_pair(response) == (201 if name in {"asset-generate", "asset-qr"} else 200, None)
    check(name, response, space, product, asset)


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
def test_unit_edit_admission_enumerates_every_real_asset_status(native):
    space, client, product, asset = seeded(native)
    from apps.admin_api.serializers_inventory_assets import InventoryAssetAdminUpdateSerializer
    assert set(InventoryAssetAdminUpdateSerializer().fields) == {
        "asset_tag", "serial_number", "box", "notes", "public_self_checkout_enabled"}
    for status in InventoryAsset.Status.values:
        with rolled_back():
            InventoryAsset.objects.filter(pk=asset.pk).update(status=status)
            before, audits = snapshot(), AuditLog.objects.count()
            url, body = command("admin-inventory-asset-detail", product, asset)
            if status in {"issued", "reserved"}:
                with no_domain_writes():
                    response = send(client, "PATCH", url, body)
                assert response.status_code == 400
                assert response.data == ["Cannot edit an asset that is currently issued or reserved."]
                assert snapshot() == before
            else:
                response = send(client, "PATCH", url, body)
                assert response_pair(response) == (200, None)
                assert InventoryAsset.objects.get(pk=asset.pk).status == status
                assert audit_delta(audits) == ["inventory.asset_updated"]


@pytest.mark.parametrize("native", [False, True], ids=["web", "native"])
@pytest.mark.parametrize("principal", ["foreign", "restricted", "suspended"])
def test_every_unit_method_checks_standing_before_the_module_switch(native, principal):
    assert_cases(LIVE, CASES)
    space, _, product, asset = seeded(native)
    if principal == "foreign":
        client = outsider(native)
        expected = (403, "permission_denied") if native else (404, "not_found")
    else:
        actor = staff_account(space, "r3a-unit-status", "space_manager")
        client = role_client(actor, space, native)
        actor.access_status = principal
        actor.save(update_fields=["access_status"])
        expected = (401, "account_" + principal) if native else (403, "permission_denied")
    for disabled in (False, True):
        with rolled_back():
            if disabled:
                switch(space, "asset_units")
            for name, method in LIVE:
                url, body = command(name, product, asset)
                before = snapshot()
                with no_domain_writes():
                    response = send(client, method, url, body)
                assert response_pair(response) == expected, (name, method, principal, disabled)
                assert snapshot() == before
        space.refresh_from_db()
