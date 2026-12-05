"""Inventory availability regression cases for the 1.0.0 mutation run."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import call, patch

import pytest
from django.db import transaction

from apps.hardware_requests.models import HardwareRequest, HardwareRequestItem
from apps.integrations.models_contract import NotificationEnvelope
from apps.inventory import availability_assets as assets
from apps.inventory import availability_projections as projections
from apps.inventory import availability_requests as requests
from apps.inventory import availability_reservations as reservations
from apps.inventory import availability_shop as shop
from apps.inventory import availability_stock as stock
from apps.inventory.availability_types import InsufficientStock, UnitReserved
from apps.inventory.availability_window import window_availability
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.procurement.models import ToBuyItem
from apps.shop.models import ShopStockMovement
from apps.shop.orders_core import create_order
from apps.shop.pricing import priced_basket
from apps.shop.services_catalogue import save_product
from tests.return_helpers import make_product, make_space, make_user
from tests.shop.helpers import line, manager, product as shop_product, shop_space

pytestmark = pytest.mark.django_db

AVAILABLE = InventoryAsset.Status.AVAILABLE
ISSUED = InventoryAsset.Status.ISSUED
DAMAGED = InventoryAsset.Status.DAMAGED


def make_individual(space, *, available=0, reserved=0, issued=0):
    return make_product(space, tracking_mode=TrackingMode.INDIVIDUAL, total_quantity=available + reserved + issued,
                        available_quantity=available, reserved_quantity=reserved, issued_quantity=issued)


def make_asset(product, tag, status=AVAILABLE):
    return InventoryAsset.objects.create(makerspace=product.makerspace, product=product, asset_tag=tag, status=status)


def make_request(space, status, **fields):
    borrower = make_user(f"{space.slug}-borrower")
    return HardwareRequest.objects.create(makerspace=space, requester=borrower, requester_username=borrower.username,
                                          status=status, **fields)


def test_return_loaned_assets_returns_only_local_issued_units_in_pk_order():
    space = make_space("mf-return-assets")
    product = make_individual(space, available=1, issued=2)
    other = make_individual(make_space("mf-return-other"), issued=1)
    first = make_asset(product, "first", ISSUED)
    foreign = make_asset(other, "foreign", ISSUED)
    available = make_asset(product, "already-available")
    second = make_asset(product, "second", ISSUED)
    with transaction.atomic():
        returned = assets.return_loaned_assets([second.pk, foreign.pk, available.pk, first.pk], space.pk)

    assert returned == [first, second]
    assert dict(InventoryAsset.objects.values_list("pk", "status")) == {
        first.pk: AVAILABLE, second.pk: AVAILABLE, available.pk: AVAILABLE, foreign.pk: ISSUED,
    }
    for unchanged in (available, foreign):
        assert InventoryAsset.objects.get(pk=unchanged.pk).updated_at == unchanged.updated_at


def test_empty_unreserved_asset_bucket_raises_insufficient_stock():
    product = make_individual(make_space("mf-empty-bucket"), issued=1)
    asset = make_asset(product, "already-issued", ISSUED)
    with transaction.atomic():
        asset = InventoryAsset.objects.select_for_update().get(pk=asset.pk)
        asset.status = AVAILABLE  # A stale status leaves the reconciled available bucket empty.
        with pytest.raises(InsufficientStock) as caught:
            assets.move_asset_status(asset, DAMAGED)

    assert type(caught.value) is InsufficientStock
    assert str(caught.value) == f"Product {product.pk} has no available_quantity stock to move."
    asset.refresh_from_db()
    assert asset.status == ISSUED


@pytest.mark.parametrize("reserved", [0, 1, 2])
def test_asset_move_respects_reservations(reserved):
    space = make_space("mf-asset-reserved")
    units = max(reserved, 1)
    product = make_individual(space, reserved=reserved, available=units - reserved)
    asset, *_ = [make_asset(product, f"asset-{n}") for n in range(units)]
    with transaction.atomic():
        asset = InventoryAsset.objects.select_for_update().get(pk=asset.pk)
        if reserved == 0:
            assert assets.move_asset_status(asset, DAMAGED) is asset
        else:
            with pytest.raises(UnitReserved) as caught:
                assets.move_asset_status(asset, DAMAGED)
            assert type(caught.value) is UnitReserved
            assert str(caught.value) == (
                f"Product {product.pk} has no spare unit on the shelf: every available unit is held "
                "by an accepted request or offer."
            )

    asset.refresh_from_db()
    product.refresh_from_db()
    assert asset.status == (DAMAGED if reserved == 0 else AVAILABLE)
    expected_damaged = 1 if reserved == 0 else 0
    assert (product.available_quantity, product.reserved_quantity, product.damaged_quantity) == (0, reserved, expected_damaged)


@pytest.mark.parametrize(("on_shelf", "reserved", "shortfall"), [(0, 1, 1), (2, 2, 0), (2, 3, 1)])
def test_stock_warnings_require_a_strict_shelf_shortfall(on_shelf, reserved, shortfall):
    space = make_space("mf-warning-shelf-edge")
    product = make_individual(space, reserved=reserved)
    for n in range(on_shelf):
        make_asset(product, f"asset-{n}")
    expected = [] if shortfall == 0 else [(product, projections.RESERVED_UNITS_UNAVAILABLE, shortfall)]
    assert projections.stock_warnings({product.pk: product}, {product.pk: 0}) == expected


def test_stock_warnings_do_not_invent_demand_for_fully_reserved_stock():
    space = make_space("mf-warning-no-demand")
    product = make_individual(space, reserved=1)
    make_asset(product, "held-on-shelf")
    assert projections.stock_warnings({product.pk: product}, {}) == []


def test_reserve_for_request_saves_only_products_with_positive_acceptance():
    space = make_space("mf-zero-accepted")
    accepted = make_product(space, "Accepted")
    declined = make_product(space, "Declined", available_quantity=5, reserved_quantity=2)
    timestamp = declined.updated_at
    request = make_request(space, HardwareRequest.Status.ACCEPTED)
    HardwareRequestItem.objects.create(request=request, product=accepted, requested_quantity=2, accepted_quantity=2)
    HardwareRequestItem.objects.create(request=request, product=declined, requested_quantity=1, accepted_quantity=0)

    with patch.object(requests, "save_stock_change", wraps=requests.save_stock_change) as saved, transaction.atomic():
        requests.reserve_for_request(request)

    assert [entry.args[0].pk for entry in saved.call_args_list] == [accepted.pk]
    accepted.refresh_from_db()
    declined.refresh_from_db()
    assert (accepted.available_quantity, accepted.reserved_quantity) == (8, 2)
    assert (declined.available_quantity, declined.reserved_quantity, declined.updated_at) == (5, 2, timestamp)


def test_individual_asset_guard_skips_zero_demand_even_when_overreserved():
    space = make_space("mf-asset-zero-demand")
    product = make_individual(space, reserved=3)
    make_asset(product, "only-unit")
    assert requests.assert_individual_assets_available(product, required_qty=0) is None
    with pytest.raises(InsufficientStock) as caught:
        requests.assert_individual_assets_available(product, required_qty=1)
    assert type(caught.value) is InsufficientStock
    assert str(caught.value) == (
        f"Insufficient available assets for product {product.pk}: requested 1, already reserved 3, available assets 1."
    )


def test_individual_asset_guard_treats_none_reserved_as_zero():
    product = make_individual(make_space("mf-asset-none-reserved"), available=1)
    make_asset(product, "only-unit")
    legacy = SimpleNamespace(pk=product.pk, tracking_mode=TrackingMode.INDIVIDUAL, reserved_quantity=None)
    assert requests.assert_individual_assets_available(legacy, required_qty=1) is None
    with pytest.raises(InsufficientStock) as caught:
        requests.assert_individual_assets_available(legacy, required_qty=2)
    assert type(caught.value) is InsufficientStock
    assert str(caught.value) == (
        f"Insufficient available assets for product {product.pk}: requested 2, already reserved 0, available assets 1."
    )


@pytest.mark.parametrize("quantity", [0, 1, 2])
def test_waitlist_release_skips_zero_and_releases_positive_quantities(quantity):
    space = make_space("mf-waitlist-release")
    product = make_product(space, total_quantity=8, available_quantity=3, reserved_quantity=5)
    timestamp = product.updated_at
    with patch.object(reservations, "save_stock_change", wraps=reservations.save_stock_change) as saved, transaction.atomic():
        assert reservations.release_waitlist_hold(product.pk, quantity) == product
    write = call(product, update_fields=["available_quantity", "reserved_quantity", "updated_at"])
    assert saved.call_args_list == ([] if quantity == 0 else [write])
    product.refresh_from_db()
    assert (product.available_quantity, product.reserved_quantity) == (3 + quantity, 5 - quantity)
    if quantity == 0:
        assert product.updated_at == timestamp


def test_shop_out_of_stock_has_message_and_nonnegative_availability():
    error = shop.OutOfStock(7, available=3)
    assert isinstance(error, InsufficientStock) is True
    assert (str(error), error.variant_id, error.available) == ("Not enough stock.", 7, 3)
    assert shop.OutOfStock(7, available=-4).available == 0


def test_shop_sellable_defaults_to_zero_for_no_stock_units(monkeypatch):
    space = shop_space("mf-empty-kit", "shop.bundles")
    kit, variant = shop_product(space, manager(space), kind="kit", stock=0, bundle_mode=True, components=[])
    assert kit.components.count() == 0
    assert shop.stock_units(variant, 1, bundles=True) == [(variant, 1)]
    assert shop.sellable(variant, bundles=True) == 0
    # Even a componentless kit falls back to the variant, so inject the defensive empty input.
    monkeypatch.setattr(shop, "stock_units", lambda variant, quantity, *, bundles: [])
    assert shop.sellable(variant, bundles=True) == 0


def test_linked_shop_sale_and_return_change_only_available_stock():
    space = shop_space("mf-linked-sale-return", "shop.consumable_link")
    actor = manager(space)
    item = make_product(space, "Resin", is_consumable=True, total_quantity=12, available_quantity=7,
                        damaged_quantity=2, lost_quantity=3)
    listing = save_product(space, {"name": "Resin bottle", "variants": [
        {"name": "1 L", "price": 30, "linked_product_id": item.pk},
    ]}, actor=actor)
    variant = listing.variants.get()
    basket = priced_basket(space, [line(variant, 2)], public=False)
    order = create_order(space, basket, channel="online", status="held", actor=actor)
    shop.hold_for_checkout(order, [(variant, 2)], expires_at=order.created_at + timedelta(minutes=15))
    shop.sell(order, [(variant, 2)], actor=actor)
    item.refresh_from_db()
    assert (item.available_quantity, item.damaged_quantity, item.lost_quantity) == (5, 2, 3)
    shop.return_to_stock(order, [(variant, 2)], actor=actor)
    item.refresh_from_db()
    assert (item.available_quantity, item.damaged_quantity, item.lost_quantity) == (7, 2, 3)


@pytest.mark.parametrize("point", [0, 1])
def test_shop_adjustment_crossing_reorder_point_one_creates_one_draft(point, django_capture_on_commit_callbacks):
    space = shop_space("mf-shop-reorder", "shop.reorder", "inventory.tobuy")
    actor = manager(space)
    _, variant = shop_product(space, actor, stock=point + 1)
    variant.reorder_point = point
    variant.save(update_fields=["reorder_point"])
    with patch.object(shop, "_after_drop", wraps=shop._after_drop) as dropped, django_capture_on_commit_callbacks(execute=True):
        adjusted = shop.adjust(variant, -1, kind=ShopStockMovement.Kind.COUNT, actor=actor, reason="Recount")
    dropped.assert_called_once_with(adjusted, point + 1)
    variant.refresh_from_db()
    assert variant.on_hand == point
    drafts = ToBuyItem.objects.filter(source_shop_variant=variant).values_list("status", "quantity")
    assert list(drafts) == ([(ToBuyItem.Status.REQUESTED, 1)] if point == 1 else [])
    assert NotificationEnvelope.objects.filter(makerspace=space, event="shop_low_stock").count() == 0


def test_shop_positive_adjustment_skips_reorder_and_zero_has_no_reorder_effect(django_capture_on_commit_callbacks):
    space = shop_space("mf-shop-adjust-nondrop", "shop.reorder", "inventory.tobuy")
    actor = manager(space)
    _, variant = shop_product(space, actor, stock=1)
    variant.reorder_point = 1
    variant.save(update_fields=["reorder_point"])
    with django_capture_on_commit_callbacks(execute=True):
        shop.adjust(variant, 0, kind=ShopStockMovement.Kind.COUNT, actor=actor, reason="Same count")
    variant.refresh_from_db()
    assert variant.on_hand == 1
    counts = ShopStockMovement.objects.filter(variant=variant, kind=ShopStockMovement.Kind.COUNT)
    assert list(counts.values_list("quantity", "balance_after")) == [(0, 1)]
    assert ToBuyItem.objects.filter(source_shop_variant=variant).count() == 0
    assert NotificationEnvelope.objects.filter(makerspace=space, event="shop_low_stock").count() == 0
    with patch.object(shop, "_after_drop", wraps=shop._after_drop) as dropped:
        shop.adjust(variant, 1, kind=ShopStockMovement.Kind.COUNT, actor=actor, reason="Found one")
    dropped.assert_not_called()
    variant.refresh_from_db()
    assert variant.on_hand == 2


@pytest.mark.parametrize("point", [0, 1])
def test_inventory_reorder_point_one_emits_one_low_stock_alert(point):
    space = make_space("mf-stock-reorder")
    product = make_product(space, total_quantity=2, available_quantity=2, reorder_point=point)
    with patch("apps.inventory.notifications_p2.fanout") as fanout, transaction.atomic():
        locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)
        locked.available_quantity = point
        stock.save_stock_change(locked, update_fields=["available_quantity", "updated_at"])
    assert [(entry.kwargs["event"], entry.kwargs["subject"]) for entry in fanout.call_args_list] == (
        [("low_stock", product)] if point == 1 else []
    )
    product.refresh_from_db()
    assert product.available_quantity == point


def test_window_availability_floors_zero_and_negative_outstanding_units():
    space = make_space("mf-window-floor")
    now = datetime(2026, 11, 1, 12, tzinfo=timezone.utc)
    starts = now + timedelta(days=2)
    request = make_request(space, HardwareRequest.Status.PARTIALLY_RETURNED, return_due_at=now + timedelta(days=1))
    fully_returned, overcounted, outstanding = [
        make_product(space, name, total_quantity=7, available_quantity=2, reserved_quantity=1, issued_quantity=4)
        for name in ("Fully returned", "Overcounted", "Outstanding")
    ]
    for product, issued, returned, damaged, missing in (
        (fully_returned, 4, 4, 0, 0),
        (overcounted, 1, 0, 1, 1),
        (outstanding, 4, 1, 0, 0),
    ):
        HardwareRequestItem.objects.create(
            request=request, product=product, requested_quantity=issued, accepted_quantity=issued, issued_quantity=issued,
            returned_quantity=returned, damaged_quantity=damaged, missing_quantity=missing,
        )
    assert window_availability([fully_returned, overcounted, outstanding], starts, starts + timedelta(days=1), now=now) == {
        fully_returned.pk: {"free": 2, "committed": 5, "back_before_window": 0, "lendable": 7},
        overcounted.pk: {"free": 2, "committed": 5, "back_before_window": 0, "lendable": 7},
        outstanding.pk: {"free": 5, "committed": 2, "back_before_window": 3, "lendable": 7},
    }


def test_individual_asset_guard_treats_missing_reserved_quantity_as_zero():
    product = make_individual(make_space("mf-asset-missing-reserved"), available=1)
    make_asset(product, "only-unit", AVAILABLE)
    stand_in = SimpleNamespace(pk=product.pk, tracking_mode=TrackingMode.INDIVIDUAL)

    assert requests.assert_individual_assets_available(stand_in, required_qty=1) is None
    with pytest.raises(InsufficientStock) as caught:
        requests.assert_individual_assets_available(stand_in, required_qty=2)

    assert type(caught.value) is InsufficientStock
    assert str(caught.value) == (
        f"Insufficient available assets for product {product.pk}: requested 2, already reserved 0, available assets 1."
    )
