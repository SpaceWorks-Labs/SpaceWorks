"""Availability's real status/bucket registry: every pair, replay and retired fence."""
from itertools import product as pairs

import pytest
from django.db import transaction

from apps.inventory import availability
from apps.inventory.availability_assets import ASSET_QUANTITY_BUCKETS, ASSET_QUANTITY_FIELDS
from apps.inventory.models import InventoryAsset
from tests.modules.switch_matrix_object_helpers import rolled_back
from tests.operations.route_support_cx11b_g4 import snapshot
from tests.return_helpers import make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]


def test_every_real_asset_status_pair_preserves_nonnegative_exact_buckets_and_replay():
    statuses = tuple(InventoryAsset.Status.values)
    assert set(statuses) == set(ASSET_QUANTITY_BUCKETS) | {"retired"}
    assert set(ASSET_QUANTITY_FIELDS) == set(ASSET_QUANTITY_BUCKETS.values())
    space = make_space("r3a-asset-buckets")
    product = make_product(space, tracking_mode="individual", total_quantity=0, available_quantity=0)
    asset = InventoryAsset.objects.create(makerspace=space, product=product, asset_tag="Unit")
    for old, new in pairs(statuses, repeat=2):
        with rolled_back():
            InventoryAsset.objects.filter(pk=asset.pk).update(status=old)
            product.refresh_from_db()
            availability.reconcile_individual_product_from_assets(product)
            before = snapshot()
            with transaction.atomic():
                locked = InventoryAsset.objects.select_for_update().get(pk=asset.pk)
                if old != new and "retired" in (old, new):
                    with pytest.raises(availability.InsufficientStock) as refused:
                        availability.move_asset_status(locked, new)
                    assert str(refused.value) == "Asset status transition is not backed by inventory quantity buckets."
                    assert snapshot() == before
                    continue
                availability.move_asset_status(locked, new)
            stored = InventoryAsset.objects.get(pk=asset.pk)
            product.refresh_from_db()
            assert stored.status == new
            expected = {field: int(ASSET_QUANTITY_BUCKETS.get(new) == field) for field in ASSET_QUANTITY_FIELDS}
            assert {field: getattr(product, field) for field in ASSET_QUANTITY_FIELDS} == expected
            assert product.total_quantity == sum(expected.values())
            # The availability primitive does not emit workflow audits, scans or
            # QR identities. Same-status replay must not even update timestamps.
            changed = snapshot()
            assert {key: value for key, value in changed.items() if key not in {"inventory.InventoryAsset", "inventory.InventoryProduct"}} == {
                key: value for key, value in before.items() if key not in {"inventory.InventoryAsset", "inventory.InventoryProduct"}}
            with transaction.atomic():
                availability.move_asset_status(InventoryAsset.objects.select_for_update().get(pk=asset.pk), new)
            assert snapshot() == changed
