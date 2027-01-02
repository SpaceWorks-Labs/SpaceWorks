"""Individual starting stock needs the asset-units module in both entry points."""
import pytest
from django.db import transaction
from django.urls import reverse
from rest_framework.exceptions import ValidationError

from apps.admin_api.bulk_import_rows import initial_stock_problem
from apps.admin_api.serializers_inventory_products import InventoryProductAdminCreateSerializer
from apps.audit.models import AuditLog
from apps.boxes.api_views_eligibility import _allowed_scanner_actions
from apps.boxes.models import Box, QrCode
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.platform import module_enabled
from tests.census.assertions_census_D07 import rollback_block
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inventory_census_D07 import answer
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory]
ADMIN = "apps/admin_api/"
UPSTREAM = "asset_units"
STOCK = {"tracking_mode": "individual", "total_quantity": 2, "available_quantity": 2}
MESSAGE = "Enable asset units before creating an individually tracked item."


def test_stock_preview_and_creation_read_asset_units_and_preserve_existing_stock():
    space = world("d13-starting-stock", {"asset_units"})
    retained = make_product(space, "Existing equipment")
    products = InventoryProduct.objects.filter(makerspace=space)
    assets = InventoryAsset.objects.filter(makerspace=space)

    def call():
        space.refresh_from_db()
        preview = initial_stock_problem(space, STOCK)
        serializer = InventoryProductAdminCreateSerializer(data={"name": "Starting equipment", **STOCK})
        assert serializer.is_valid(), serializer.errors
        try:
            with rollback_block():
                product = serializer.save(makerspace=space)
                assert product.pk != retained.pk
                units = list(assets.filter(product=product).order_by("pk").values_list("status", flat=True))
                result = (product.total_quantity, product.available_quantity, units)
                transaction.set_rollback(True)
        except ValidationError as exc:
            assert exc.detail["code"].code == "invalid"
            result = exc.detail
        return preview, result

    reader_cycle(
        space, UPSTREAM, call,
        expected_on=(("", {}), (2, 2, ["available", "available"])),
        expected_off=(("module_disabled", {"tracking_mode": MESSAGE}),
                      {"detail": MESSAGE, "code": "module_disabled", "module": UPSTREAM}),
        readers={(ADMIN + "bulk_import_rows.py", "initial_stock_problem"),
                 (ADMIN + "serializers_inventory_products.py", "InventoryProductAdminCreateSerializer.create")},
        retained=(products, assets),
    )


def test_box_qr_contents_action_reads_the_container_switch():
    space = world("d13-box-qr-actions", {"containers"})
    actor = staff_account(space, "d13-box-inventory-manager", "inventory_manager")
    box = Box.objects.create(makerspace=space, label="Retained tool box")
    qr = QrCode.objects.create(makerspace=space, target_type="box", target_id=box.pk, payload=box.code)

    def call():
        fresh = QrCode.objects.select_related("makerspace").get(pk=qr.pk)
        return _allowed_scanner_actions(actor, fresh)

    reader_cycle(
        space, "containers", call,
        expected_on=["contents", "move_container", "record_scan", "revoke", "view"],
        expected_off=["move_container", "record_scan", "revoke", "view"],
        readers={("apps/boxes/api_views_eligibility.py", "_allowed_scanner_actions")},
        retained=(Box.objects.filter(pk=box.pk), QrCode.objects.filter(pk=qr.pk)),
    )


@pytest.mark.parametrize("upstream", ["asset_units", "public_inventory"])
def test_unit_retirement_rechecks_modules_and_keeps_stock_while_off(upstream):
    space = world("d13-retire-unit", {"asset_units"})
    product = make_product(space, "Retained unit", tracking_mode="individual", total_quantity=1, available_quantity=1)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="D13-UNIT")
    qr = QrCode.objects.create(makerspace=space, target_type="asset", target_id=asset.pk)
    route = "admin-inventory-asset-retire"
    url = reverse(route, args=[asset.pk])
    audit = AuditLog.objects.filter(makerspace=space, action__in=["inventory.asset_retired", "qr.revoked"])

    def call():
        space.refresh_from_db()
        if not module_enabled(space, "asset_units"):
            with no_domain_writes(route_name=route):
                response = space._d13_settings_client.post(url, {}, format="json")
            return (*answer(response), response.data["module"])
        with rollback_block():
            response = space._d13_settings_client.post(url, {}, format="json")
            assert answer(response) == (200, None), response.data
            assert (response.data["id"], response.data["status"]) == (asset.pk, "retired")
            assert InventoryAsset.objects.get(pk=asset.pk).status == "retired"
            assert QrCode.objects.get(pk=qr.pk).status == "revoked"
            stock = InventoryProduct.objects.get(pk=product.pk)
            assert (stock.total_quantity, stock.available_quantity) == (0, 0)
            assert list(audit.order_by("pk").values_list("action", "target_id")) == [
                ("qr.revoked", str(qr.pk)), ("inventory.asset_retired", str(asset.pk)),
            ]
            transaction.set_rollback(True)
        return (*answer(response), response.data["status"])

    allowed = (200, None, "retired")
    reader_cycle(
        space, upstream, call, expected_on=allowed,
        expected_off=(404, "module_disabled", upstream),
        readers={(ADMIN + "views_assets.py", "InventoryAssetRetireView.post")},
        retained=(InventoryProduct.objects.filter(pk=product.pk), InventoryAsset.objects.filter(pk=asset.pk),
                  QrCode.objects.filter(pk=qr.pk), audit),
    )
