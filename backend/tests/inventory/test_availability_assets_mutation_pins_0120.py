"""Mutation pins (decision 457, MUT-A): serialized-asset bucket math in the availability module."""
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from apps.inventory import availability
from apps.inventory import availability_assets
from apps.inventory.availability_stock import save_stock_change
from apps.inventory.models import InventoryAsset, InventoryProduct
from tests.return_helpers import make_product, make_space

pytestmark = pytest.mark.django_db

ALL_FIELDS = ["available_quantity", "reserved_quantity", "issued_quantity", "damaged_quantity",
              "lost_quantity", "needs_fix_quantity"]


def individual(space, name="Scope", **buckets):
    buckets.setdefault("total_quantity", 0)
    buckets.setdefault("available_quantity", 0)
    return make_product(space, name=name, tracking_mode="individual", **buckets)


def assets(product, **counts):
    n = 0
    for status, how_many in counts.items():
        for _ in range(how_many):
            n += 1
            InventoryAsset.objects.create(makerspace=product.makerspace, product=product,
                                          asset_tag=f"{product.pk}-{status}-{n}", status=status)


def buckets(product):
    row = InventoryProduct.objects.get(pk=product.pk)
    return tuple(getattr(row, field) for field in (*ALL_FIELDS, "total_quantity"))


def test_the_bucket_map_covers_exactly_the_six_stock_statuses():
    assert availability_assets.ASSET_QUANTITY_BUCKETS == {
        "available": "available_quantity", "reserved": "reserved_quantity", "issued": "issued_quantity",
        "damaged": "damaged_quantity", "lost": "lost_quantity", "maintenance": "needs_fix_quantity"}
    assert availability_assets.ASSET_QUANTITY_FIELDS == tuple(ALL_FIELDS)


def test_reconcile_rebuilds_every_bucket_and_the_total_from_the_asset_rows():
    space = make_space("amp-reconcile")
    product = individual(space, total_quantity=99, available_quantity=5)
    other = individual(space, "Other", total_quantity=5, available_quantity=5)
    assets(product, available=2, reserved=1, issued=1, damaged=1, lost=1, maintenance=1, retired=1)
    assets(other, available=5)
    product = InventoryProduct.objects.get(pk=product.pk)
    with patch("apps.inventory.availability_assets.save_stock_change", wraps=save_stock_change) as saved:
        result = availability.reconcile_individual_product_from_assets(product)
    assert result is product
    assert buckets(product) == (2, 1, 1, 1, 1, 1, 7)  # the retired unit is in no bucket and not in the total
    saved.assert_called_once()
    assert saved.call_args.kwargs["update_fields"] == [*ALL_FIELDS, "total_quantity", "updated_at"]
    assert buckets(other) == (5, 0, 0, 0, 0, 0, 5)


def test_reconcile_saves_only_the_buckets_that_drifted():
    space = make_space("amp-partial")
    product = individual(space, available_quantity=2, issued_quantity=1, damaged_quantity=1, lost_quantity=1,
                         needs_fix_quantity=1, total_quantity=7)
    assets(product, available=2, reserved=1, issued=1, damaged=1, lost=1, maintenance=1)
    product = InventoryProduct.objects.get(pk=product.pk)
    with patch("apps.inventory.availability_assets.save_stock_change", wraps=save_stock_change) as saved:
        availability.reconcile_individual_product_from_assets(product)
    assert saved.call_args.kwargs["update_fields"] == ["reserved_quantity", "updated_at"]
    assert buckets(product) == (2, 1, 1, 1, 1, 1, 7)


def test_reconcile_writes_nothing_when_the_product_already_matches():
    space = make_space("amp-match")
    product = individual(space, available_quantity=2, issued_quantity=1, total_quantity=3)
    assets(product, available=2, issued=1)
    product = InventoryProduct.objects.get(pk=product.pk)
    with patch("apps.inventory.availability_assets.save_stock_change") as saved:
        assert availability.reconcile_individual_product_from_assets(product) is product
    saved.assert_not_called()


def test_reconcile_leaves_a_quantity_tracked_product_alone():
    space = make_space("amp-quantity")
    product = make_product(space, available_quantity=4, total_quantity=4)
    assets(product, available=1, issued=2)
    with patch("apps.inventory.availability_assets.save_stock_change") as saved:
        assert availability.reconcile_individual_product_from_assets(product) is product
    saved.assert_not_called()
    assert buckets(product) == (4, 0, 0, 0, 0, 0, 4)


def test_moving_an_asset_reconciles_first_then_moves_exactly_one_unit():
    space = make_space("amp-move")
    product = individual(space, available_quantity=5, total_quantity=9)  # drifted: the asset rows say 2 / 1
    assets(product, available=2, issued=1)
    asset = InventoryAsset.objects.filter(product=product, status="available").first()
    with patch("apps.inventory.availability_assets.save_stock_change", wraps=save_stock_change) as saved:
        moved = availability.move_asset_status(asset, "issued")
    assert moved is asset and asset.status == "issued"
    assert InventoryAsset.objects.get(pk=asset.pk).status == "issued"
    assert buckets(product) == (1, 0, 2, 0, 0, 0, 3)
    assert saved.call_args_list[-1].kwargs["update_fields"] == ["available_quantity", "issued_quantity", "updated_at"]


def test_moving_the_last_unit_out_of_a_bucket_is_allowed():
    space = make_space("amp-last")
    product = individual(space, reserved_quantity=1, total_quantity=1)
    assets(product, reserved=1)
    asset = InventoryAsset.objects.get(product=product)
    availability.move_asset_status(asset, "issued")
    assert buckets(product) == (0, 0, 1, 0, 0, 0, 1)


def test_moving_an_asset_to_its_own_status_changes_nothing():
    space = make_space("amp-same")
    product = individual(space, available_quantity=7, total_quantity=7)  # drifted, must stay untouched
    assets(product, available=1)
    asset = InventoryAsset.objects.get(product=product)
    assert availability.move_asset_status(asset, "available") is asset
    assert buckets(product) == (7, 0, 0, 0, 0, 0, 7)


def test_moving_to_or_from_a_status_with_no_bucket_is_refused():
    space = make_space("amp-nobucket")
    product = individual(space, available_quantity=2, total_quantity=2)
    assets(product, available=1, retired=1)
    available_asset = InventoryAsset.objects.get(product=product, status="available")
    retired_asset = InventoryAsset.objects.get(product=product, status="retired")
    message = "Asset status transition is not backed by inventory quantity buckets."
    with pytest.raises(availability.InsufficientStock, match=message):
        availability.move_asset_status(available_asset, "retired")
    with pytest.raises(availability.InsufficientStock, match=message):
        availability.move_asset_status(retired_asset, "available")
    assert InventoryAsset.objects.get(pk=available_asset.pk).status == "available"


def test_moving_out_of_an_empty_bucket_is_refused_with_the_bucket_named():
    space = make_space("amp-empty")
    product = individual(space, available_quantity=1, total_quantity=1)
    assets(product, available=1)
    asset = InventoryAsset.objects.get(product=product)
    asset.status = "reserved"  # a stale in-memory status: the rows hold no reserved unit
    with pytest.raises(availability.InsufficientStock) as caught:
        availability.move_asset_status(asset, "issued")
    assert str(caught.value) == f"Product {product.pk} has no reserved_quantity stock to move."
    assert buckets(product) == (1, 0, 0, 0, 0, 0, 1)


def test_moving_an_asset_outside_a_transaction_is_a_programming_error():
    space = make_space("amp-atomic")
    product = individual(space, available_quantity=1, total_quantity=1)
    assets(product, available=1)
    asset = InventoryAsset.objects.get(product=product)
    with patch("apps.inventory.availability_assets.connection", SimpleNamespace(in_atomic_block=False)):
        with pytest.raises(RuntimeError, match="move_asset_status must be called inside transaction.atomic()."):
            availability.move_asset_status(asset, "issued")
    assert InventoryAsset.objects.get(pk=asset.pk).status == "available"
