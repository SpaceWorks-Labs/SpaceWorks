"""Every serialized-asset bucket pair through the owning availability module."""
from itertools import product

import pytest
from django.db import transaction

from apps.audit.models import AuditLog
from apps.inventory import availability
from apps.inventory.availability_assets import ASSET_QUANTITY_BUCKETS
from apps.inventory.models import InventoryAsset, TrackingMode
from tests.census.discovery_census_D10 import choices
from tests.census.support_census_D10 import snapshot
from tests.return_helpers import make_product, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_inventory, pytest.mark.area_asset_units]
BUCKETS = {
    "available": "available_quantity", "reserved": "reserved_quantity", "issued": "issued_quantity",
    "damaged": "damaged_quantity", "lost": "lost_quantity", "maintenance": "needs_fix_quantity",
}


def test_asset_bucket_registry_and_all_saved_states_have_exact_contracts():
    assert dict(ASSET_QUANTITY_BUCKETS) == BUCKETS
    assert set(choices(InventoryAsset)) == set(BUCKETS) | {"retired"}


@pytest.mark.parametrize("source,target", list(product(choices(InventoryAsset), repeat=2)))
def test_asset_bucket_command_from_every_live_pair(source, target):
    space = make_space("d10-asset-pairs")
    # Initial counters are fixture state. Only availability moves the tested unit.
    values = {field: int(state == source) for state, field in BUCKETS.items()}
    row = make_product(space, tracking_mode=TrackingMode.INDIVIDUAL,
                       total_quantity=int(source in BUCKETS), **values)
    asset = InventoryAsset.objects.create(makerspace=space, product=row, asset_tag="D10 unit", status=source)
    before, audits = snapshot(), AuditLog.objects.count()
    with transaction.atomic():
        locked = InventoryAsset.objects.select_for_update().get(pk=asset.pk)
        if source != target and (source not in BUCKETS or target not in BUCKETS):
            with pytest.raises(availability.InsufficientStock) as failure:
                availability.move_asset_status(locked, target)
            assert str(failure.value) == "Asset status transition is not backed by inventory quantity buckets."
            assert snapshot() == before
            return
        result = availability.move_asset_status(locked, target)
    asset.refresh_from_db()
    row.refresh_from_db()
    assert (result.pk, asset.status) == (asset.pk, target)
    assert {field: getattr(row, field) for field in BUCKETS.values()} == {
        field: int(state == target) for state, field in BUCKETS.items()}
    assert row.total_quantity == int(target in BUCKETS)
    assert AuditLog.objects.count() == audits  # Low-level quantity helper; workflows own audits.
    if source == target:
        assert snapshot() == before
    after = snapshot()
    with transaction.atomic():
        locked = InventoryAsset.objects.select_for_update().get(pk=asset.pk)
        assert availability.move_asset_status(locked, target).pk == asset.pk
    assert snapshot() == after
