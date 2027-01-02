"""Asset generation replays its receipt without consuming another stock or QR slot."""
from hashlib import sha256

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.boxes.models import QrCode
from apps.inventory.models import InventoryAsset
from apps.operations.models import AssetGenerationReceipt
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.inventory_census_D07 import answer
from tests.modules.switch_matrix_helpers import MODULE_KEYS, live_space
from tests.return_helpers import make_member, make_product

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_inventory, pytest.mark.area_audit]
CASES = ("apps.operations.views_qr_batches.AssetGenerateView:POST",)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_asset_generation_replays_one_unit_and_refuses_changed_count(transport):
    space = live_space("d02-generate-asset", MODULE_KEYS)
    actor = make_member("d02-generate-manager", space)
    product = make_product(space, tracking_mode="individual", total_quantity=0, available_quantity=0)
    world = world_for(space, actor, product=product)
    path = reverse("asset-generate", args=[product.pk])
    request = prepare_replay(world, path, transport=transport, values={"count": 1, "add_units": True})
    request.telemetry = for_request(world, path, request.prepared.world.native_grant)
    different = request.changed({"count": 2})
    assert request.headers == different.headers
    key = request.headers["HTTP_IDEMPOTENCY_KEY"]
    receipts = AssetGenerationReceipt.objects.filter(
        makerspace=space, key_fingerprint=sha256(f"{actor.pk}:{key}".encode()).hexdigest(),
    )
    assets = InventoryAsset.objects.filter(product=product)
    codes = QrCode.objects.filter(makerspace=space, target_type="asset")
    audits = AuditLog.objects.filter(makerspace=space, action="asset_units.generated", target_id=str(product.pk))
    assert receipts.count() == assets.count() == codes.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    asset, qr, receipt = assets.get(), codes.get(), receipts.get()
    row, = first.data["assets"]
    assert (row["id"], row["qr"]["id"], qr.target_id, row["qr"]["payload"]) == (asset.pk, qr.pk, asset.pk, qr.payload)
    assert receipt.result == {"assets": [{
        **row, "qr": {field: value for field, value in row["qr"].items() if field != "payload"},
    }], "print_batch_id": None}
    product.refresh_from_db()
    assert (product.total_quantity, product.available_quantity, audits.get().meta) == (1, 1, {"count": 1})

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    conflict = different.send()
    assert answer(conflict) == (409, "idempotency_key_reused"), conflict.data
    assert receipts.get().pk == receipt.pk and assets.get().pk == asset.pk and codes.get().pk == qr.pk
    unchanged(before)
