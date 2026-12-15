"""Both QR asset generation service entry points read the live module."""
import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.guards import SurfaceOff
from apps.operations.models import AssetGenerationReceipt
from apps.operations.serializers import AssetGenerateSerializer
from apps.operations.services_qr_assets import generate_assets_response, generate_assets_with_qr
from tests.census.assertions_census_D07 import rollback_block
from tests.census.read_sites_census_D13 import reader_cycle
from tests.census.switches_census_D13 import world
from tests.fixed_roles.helpers import staff_account
from tests.return_helpers import make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory]
READER = "apps/operations/services_qr_assets.py"


@pytest.mark.parametrize("keyed", [False, True], ids=["generation", "keyed-response"])
def test_asset_generation_services_refuse_dormant_units_before_writes(keyed):
    space = world("d13-generate-units", {"asset_units"})
    actor = staff_account(space, "d13-generation-manager", "inventory_manager")
    product = make_product(space, "Retained unit product", tracking_mode="individual",
                           total_quantity=0, available_quantity=0)
    units = InventoryAsset.objects.filter(product=product)
    codes = QrCode.objects.filter(makerspace=space, target_type="asset")
    receipts = AssetGenerationReceipt.objects.filter(makerspace=space)
    audits = AuditLog.objects.filter(makerspace=space, action="asset_units.generated", target_id=str(product.pk))
    serializer = AssetGenerateSerializer(data={"count": 1, "add_units": keyed})
    assert serializer.is_valid(), serializer.errors

    def call():
        try:
            with rollback_block():
                if keyed:
                    result = generate_assets_response(actor, product, serializer.validated_data, "d13-first-unit")
                    row, = result["assets"]
                    asset_id, qr_id, batch = row["id"], row["qr"]["id"], result["print_batch_id"]
                else:
                    created, batch = generate_assets_with_qr(actor, product, serializer.validated_data)
                    row, = created
                    asset_id, qr_id = row["asset"].pk, row["qr"].pk
                assert batch is None
                unit, qr = units.get(), codes.get()
                assert (unit.pk, qr.pk, qr.target_id, qr.status) == (asset_id, qr_id, asset_id, "active")
                stock = InventoryProduct.objects.get(pk=product.pk)
                assert (stock.total_quantity, stock.available_quantity) == (1, 1)
                assert audits.get().meta == {"count": 1}
                assert receipts.count() == int(keyed)
                transaction.set_rollback(True)
        except SurfaceOff as exc:
            return exc.status_code, exc.detail["code"], exc.detail["module"]
        return "one_labeled_unit"

    reader = "generate_assets_response" if keyed else "generate_assets_with_qr"
    reader_cycle(
        space, "asset_units", call, expected_on="one_labeled_unit",
        expected_off=(404, "module_disabled", "asset_units"), readers={(READER, reader)},
        retained=(InventoryProduct.objects.filter(pk=product.pk), units, codes, receipts, audits),
    )
