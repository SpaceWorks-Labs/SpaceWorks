"""Mutation pins (decision 457, MUT-A): shop stock math in the availability module (holds, sales, returns, counts)."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.utils import timezone

from apps.inventory import availability, availability_shop as shop
from apps.inventory.availability import InsufficientStock, OutOfStock
from apps.inventory.models import InventoryProduct
from apps.operations.models import InventoryAdjustment
from apps.shop.models import ShopCheckoutHold, ShopStockMovement, ShopVariant
from tests.shop.helpers import line, manager, product, shop_space

pytestmark = pytest.mark.django_db


def make_order(space, actor, variant, quantity=1):
    from apps.shop.orders_core import create_order
    from apps.shop.pricing import priced_basket
    return create_order(space, priced_basket(space, [line(variant, quantity)], public=False),
                        channel="online", status="held", actor=actor)


def world(slug, stock=5, *features, **extra):
    space = shop_space(slug, *features)
    sm = manager(space)
    _row, variant = product(space, sm, stock=stock, **extra)
    return space, sm, variant


def reload(variant):
    variant.refresh_from_db()
    return variant


def linked_variant(space, sm, available, name="Resin"):
    from apps.shop.services_catalogue import save_product
    item = InventoryProduct.objects.create(makerspace=space, name=name, is_consumable=True,
                                           available_quantity=available, total_quantity=available)
    row = save_product(space, {"name": f"{name} bottle", "variants": [{"name": "1 L", "price": 30,
                                                                       "linked_product_id": item.pk}]}, actor=sm)
    return item, row.variants.get()


def later():
    return timezone.now() + timedelta(minutes=15)


def test_out_of_stock_never_reports_negative_availability():
    assert issubclass(OutOfStock, InsufficientStock) and str(OutOfStock(5, 2)) == "Not enough stock."
    assert (OutOfStock(5, 2).variant_id, OutOfStock(5, 2).available) == (5, 2)
    assert OutOfStock(5, -3).available == 0 and OutOfStock(5).available == 0 and OutOfStock(5, "4").available == 4


def test_stock_units_expand_only_a_bundle_kit_and_only_when_asked():
    from apps.shop.models import ShopProduct
    from apps.shop.services_catalogue import save_product
    space, sm, part = world("asp-units", 5, "shop.bundles")
    kit = save_product(space, {"kind": "kit", "name": "Kit", "bundle_mode": True, "price": 10,
                               "components": [{"variant_id": part.pk, "quantity": 3}]}, actor=sm)
    kit_variant = kit.variants.get()
    assert shop.stock_units(kit_variant, 2, bundles=True) == [(part, 6)]
    assert shop.stock_units(kit_variant, 2) == [(kit_variant, 2)]
    assert shop.stock_units(part, 4, bundles=True) == [(part, 4)]
    kit.components.all().delete()
    assert shop.stock_units(ShopVariant.objects.get(pk=kit_variant.pk), 2, bundles=True) == [(kit_variant, 2)]
    assert ShopProduct.objects.get(pk=kit.pk).bundle_mode is True


def test_available_is_on_hand_less_holds_and_never_negative_for_own_stock():
    space, sm, variant = world("asp-avail", 5)
    ShopVariant.objects.filter(pk=variant.pk).update(held=2)
    assert shop.available(reload(variant)) == 3
    # The DB check shop_variant_held_within_stock forbids held > on_hand for own stock, so the
    # defensive floor at zero is pinned on an unsaved, over-held row.
    over_held = reload(variant)
    over_held.held = 9
    assert shop.available(over_held) == 0


def test_a_linked_variant_reads_the_inventory_count_less_every_linked_hold():
    space, sm, variant = world("asp-avail-linked", 0, "shop.consumable_link")
    item, first = linked_variant(space, sm, 6)
    from apps.shop.services_catalogue import save_product
    row = save_product(space, {"name": "Second", "variants": [{"name": "S", "price": 5, "linked_product_id": item.pk}]}, actor=sm)
    second = row.variants.get()
    ShopVariant.objects.filter(pk=first.pk).update(held=1)
    ShopVariant.objects.filter(pk=second.pk).update(held=2)
    assert shop.available(reload(first)) == 3 and shop.available(reload(second)) == 3
    ShopVariant.objects.filter(pk=second.pk).update(held=20)
    assert shop.available(reload(first)) == 0
    assert shop.available(ShopVariant(linked_product_id=987654)) == 0  # the linked item is gone: nothing to sell


def test_sellable_is_limited_by_the_scarcest_part_of_a_kit():
    from apps.shop.services_catalogue import save_product
    space, sm, part = world("asp-sellable", 9, "shop.bundles")
    _row, other = product(space, sm, name="Other", sku="o", stock=5)
    kit = save_product(space, {"kind": "kit", "name": "Kit", "bundle_mode": True, "price": 10, "components": [
        {"variant_id": part.pk, "quantity": 2}, {"variant_id": other.pk, "quantity": 3}]}, actor=sm)
    variant = kit.variants.get()
    assert shop.sellable(variant, bundles=True) == 1  # 9 // 2 = 4 and 5 // 3 = 1
    assert shop.sellable(part) == 9


def test_a_checkout_hold_keeps_units_aside_and_records_the_hold_rows():
    space, sm, variant = world("asp-hold", 5)
    order = make_order(space, sm, variant, 3)
    expires = later()
    shop.hold_for_checkout(order, [(variant, 1), (variant, 2)], expires_at=expires)  # merged per variant
    assert reload(variant).held == 3 and variant.on_hand == 5
    hold = ShopCheckoutHold.objects.get(order=order)
    assert (hold.variant_id, hold.quantity, hold.expires_at, hold.makerspace_id) == (variant.pk, 3, expires, space.pk)
    assert (hold.released_at, hold.release_reason) == (None, "")


def test_a_checkout_hold_takes_exactly_what_is_free_and_is_all_or_nothing():
    space, sm, first = world("asp-hold-edge", 2)
    _row, second = product(space, sm, name="Second", sku="s2", stock=1)
    order = make_order(space, sm, first, 2)
    with pytest.raises(OutOfStock) as caught:
        shop.hold_for_checkout(order, [(first, 2), (second, 2)], expires_at=later())
    assert (caught.value.variant_id, caught.value.available) == (second.pk, 1)
    assert reload(first).held == 0 and reload(second).held == 0 and not ShopCheckoutHold.objects.exists()
    shop.hold_for_checkout(order, [(first, 2), (second, 1)], expires_at=later())  # exactly the free stock
    assert (reload(first).held, reload(second).held) == (2, 1)


def test_releasing_holds_returns_the_count_and_never_drives_held_negative():
    space, sm, variant = world("asp-release", 5)
    order = make_order(space, sm, variant, 3)
    shop.hold_for_checkout(order, [(variant, 3)], expires_at=later())
    ShopVariant.objects.filter(pk=variant.pk).update(held=1)  # drifted below the hold
    assert shop.release_hold(order, ShopCheckoutHold.Reason.EXPIRED) == 1
    assert reload(variant).held == 0
    hold = ShopCheckoutHold.objects.get(order=order)
    assert hold.release_reason == "expired" and hold.released_at is not None
    assert shop.release_hold(order, ShopCheckoutHold.Reason.EXPIRED) == 0  # nothing live left


def test_a_sale_spends_the_hold_writes_the_movement_and_marks_the_hold_sold():
    space, sm, variant = world("asp-sell", 5)
    order = make_order(space, sm, variant, 3)
    shop.hold_for_checkout(order, [(variant, 3)], expires_at=later())
    shop.sell(order, [(variant, 3)], actor=sm)
    assert (reload(variant).on_hand, variant.held) == (2, 0)
    sale = ShopStockMovement.objects.get(variant=variant, kind="sale")
    assert (sale.quantity, sale.balance_after, sale.reason, sale.order_id, sale.actor_id, sale.makerspace_id) == (
        -3, 2, "Sold", order.pk, sm.pk, space.pk)
    hold = ShopCheckoutHold.objects.get(order=order)
    assert hold.release_reason == "sold" and hold.released_at is not None


def test_a_sale_without_a_hold_takes_free_stock_and_records_the_given_reason():
    space, sm, variant = world("asp-sell-free", 5)
    order = make_order(space, sm, variant, 5)
    shop.sell(order, [(variant, 5)], actor=sm, reason="Counter sale")
    assert (reload(variant).on_hand, variant.held) == (0, 0)
    assert ShopStockMovement.objects.get(variant=variant, kind="sale").reason == "Counter sale"
    with pytest.raises(OutOfStock) as caught:
        shop.sell(order, [(variant, 1)], actor=sm)
    assert (caught.value.variant_id, caught.value.available) == (variant.pk, 0)


def test_a_sale_may_use_its_own_hold_but_not_another_orders():
    space, sm, variant = world("asp-sell-own", 5)
    mine, theirs = make_order(space, sm, variant, 2), make_order(space, sm, variant, 2)
    shop.hold_for_checkout(mine, [(variant, 2)], expires_at=later())
    shop.hold_for_checkout(theirs, [(variant, 2)], expires_at=later())  # held is now 4 of 5
    with pytest.raises(OutOfStock) as caught:
        shop.sell(mine, [(variant, 4)], actor=sm)  # 2 kept + 1 free = 3 reachable
    assert caught.value.available == 3
    shop.sell(mine, [(variant, 3)], actor=sm)  # exactly kept + free
    assert (reload(variant).on_hand, variant.held) == (2, 2)


def test_a_sale_is_all_or_nothing_across_variants():
    space, sm, first = world("asp-sell-atomic", 3)
    _row, second = product(space, sm, name="Second", sku="s3", stock=1)
    order = make_order(space, sm, first, 1)
    with pytest.raises(OutOfStock):
        shop.sell(order, [(first, 1), (second, 2)], actor=sm)
    assert (reload(first).on_hand, reload(second).on_hand) == (3, 1)
    assert not ShopStockMovement.objects.filter(kind="sale").exists()


def test_a_hold_for_a_variant_no_longer_in_the_order_goes_back_as_cancelled():
    space, sm, first = world("asp-sell-drop", 4)
    _row, dropped = product(space, sm, name="Dropped", sku="s4", stock=4)
    order = make_order(space, sm, first, 1)
    shop.hold_for_checkout(order, [(first, 1), (dropped, 3)], expires_at=later())
    shop.sell(order, [(first, 1)], actor=sm)
    assert (reload(dropped).held, dropped.on_hand) == (0, 4)
    hold = ShopCheckoutHold.objects.get(order=order, variant=dropped)
    assert hold.release_reason == "cancelled" and hold.released_at is not None


def test_a_linked_sale_moves_the_inventory_count_through_the_adjustment_ledger():
    space, sm, seed = world("asp-sell-linked", 0, "shop.consumable_link")
    item, variant = linked_variant(space, sm, 6)
    order = make_order(space, sm, variant, 4)
    shop.hold_for_checkout(order, [(variant, 4)], expires_at=later())
    shop.sell(order, [(variant, 4)], actor=sm)
    assert InventoryProduct.objects.get(pk=item.pk).available_quantity == 2 and reload(variant).held == 0
    adjustment = InventoryAdjustment.objects.get(product=item)
    assert (adjustment.delta_available, adjustment.reason, adjustment.created_by_id) == (
        -4, f"Shop order #{order.pk}", sm.pk)
    assert ShopStockMovement.objects.get(variant=variant, kind="sale").balance_after == 2


def test_returned_units_go_back_on_the_shelf_or_are_written_off_without_moving_the_count():
    space, sm, variant = world("asp-return", 5)
    order = make_order(space, sm, variant, 2)
    shop.return_to_stock(order, [(variant, 2)], actor=sm, reason="changed mind")
    assert reload(variant).on_hand == 7
    back = ShopStockMovement.objects.get(variant=variant, kind="returned")
    assert (back.quantity, back.balance_after, back.reason, back.order_id, back.actor_id) == (
        2, 7, "changed mind", order.pk, sm.pk)
    shop.return_to_stock(order, [(variant, 3)], actor=sm, write_off=True, reason="broken")
    assert reload(variant).on_hand == 7
    off = ShopStockMovement.objects.get(variant=variant, kind="written_off")
    assert (off.quantity, off.balance_after, off.reason, off.order_id) == (0, 7, "broken", order.pk)


def test_a_linked_return_goes_back_to_the_inventory_count():
    space, sm, seed = world("asp-return-linked", 0, "shop.consumable_link")
    item, variant = linked_variant(space, sm, 1)
    order = make_order(space, sm, variant, 1)
    shop.return_to_stock(order, [(variant, 2)], actor=sm)
    assert InventoryProduct.objects.get(pk=item.pk).available_quantity == 3
    assert InventoryAdjustment.objects.get(product=item).reason == f"Shop return, order #{order.pk}"
    assert ShopStockMovement.objects.get(variant=variant, kind="returned").balance_after == 3


def test_restock_adds_whole_units_and_refuses_anything_else():
    space, sm, variant = world("asp-restock", 1)
    for bad in (0, -1, True, "2", 1.5):
        with pytest.raises(InsufficientStock, match="Restock quantity must be a positive whole number."):
            shop.restock(variant, bad, actor=sm)
    locked = shop.restock(variant, 4, actor=sm, reason="r" * 300)
    assert locked.on_hand == 5 and reload(variant).on_hand == 5
    movement = ShopStockMovement.objects.filter(variant=variant, kind="restock").order_by("-pk").first()
    assert (movement.quantity, movement.balance_after, len(movement.reason)) == (4, 5, 200)


def test_a_linked_variant_cannot_be_restocked_or_adjusted_here():
    space, sm, seed = world("asp-linked-refuse", 0, "shop.consumable_link")
    item, variant = linked_variant(space, sm, 3)
    with pytest.raises(InsufficientStock, match="restock it in the inventory."):
        shop.restock(variant, 1, actor=sm)
    with pytest.raises(InsufficientStock, match="adjust it in the inventory."):
        shop.adjust(variant, -1, kind="count", actor=sm, reason="recount")


def test_an_adjustment_needs_a_known_kind_and_a_reason():
    space, sm, variant = world("asp-adjust-guard", 5)
    for kind, reason in (("sale", "x"), ("restock", "x"), ("count", ""), ("count", "   ")):
        with pytest.raises(InsufficientStock, match="An adjustment needs a kind and a reason."):
            shop.adjust(variant, -1, kind=kind, actor=sm, reason=reason)
    assert reload(variant).on_hand == 5


def test_an_adjustment_cannot_go_below_zero_or_below_the_live_holds():
    space, sm, variant = world("asp-adjust-floor", 5)
    order = make_order(space, sm, variant, 3)
    shop.hold_for_checkout(order, [(variant, 3)], expires_at=later())
    with pytest.raises(OutOfStock) as caught:
        shop.adjust(variant, -3, kind="damage", actor=sm, reason="dropped")  # 2 left < 3 held
    assert (caught.value.variant_id, caught.value.available) == (variant.pk, 2)
    done = shop.adjust(variant, -2, kind="damage", actor=sm, reason="dropped")  # exactly down to the holds
    assert done.on_hand == 3
    move = ShopStockMovement.objects.get(variant=variant, kind="damage")
    assert (move.quantity, move.balance_after, move.reason, move.actor_id) == (-2, 3, "dropped", sm.pk)
    plain_space, plain_sm, plain = world("asp-adjust-zero", 2)
    with pytest.raises(OutOfStock):
        shop.adjust(plain, -3, kind="count", actor=plain_sm, reason="recount")
    assert shop.adjust(plain, -2, kind="count", actor=plain_sm, reason="recount").on_hand == 0
    assert shop.adjust(plain, 6, kind="count", actor=plain_sm, reason="found").on_hand == 6


@pytest.mark.parametrize("on_hand, point, sold, fires", [
    (5, 3, 2, True),    # 5 -> 3 lands on the reorder point
    (5, 3, 3, True),    # 5 -> 2 goes through it
    (3, 3, 1, False),   # already at the point: not a new crossing
    (6, 3, 2, False),   # still above it
    (5, 0, 5, False),   # no reorder point
])
def test_a_drop_to_the_reorder_point_schedules_one_after_commit_notice(on_hand, point, sold, fires,
                                                                      django_capture_on_commit_callbacks):
    space, sm, variant = world(f"asp-drop-{on_hand}-{point}-{sold}", on_hand)
    ShopVariant.objects.filter(pk=variant.pk).update(reorder_point=point)
    order = make_order(space, sm, variant, sold)
    with patch("apps.shop.reorder.stock_fell") as fell, django_capture_on_commit_callbacks(execute=True):
        shop.sell(order, [(variant, sold)], actor=sm)
    assert [call.args for call in fell.call_args_list] == ([(variant.pk,)] if fires else [])


def test_only_a_negative_adjustment_or_own_stock_can_trigger_the_reorder_notice(django_capture_on_commit_callbacks):
    space, sm, variant = world("asp-drop-adjust", 5, "shop.consumable_link")
    ShopVariant.objects.filter(pk=variant.pk).update(reorder_point=3)
    with patch("apps.shop.reorder.stock_fell") as fell, django_capture_on_commit_callbacks(execute=True):
        shop.adjust(variant, 2, kind="count", actor=sm, reason="found")
        shop.adjust(variant, -5, kind="count", actor=sm, reason="lost")
    assert [call.args for call in fell.call_args_list] == [(variant.pk,)]
    item, linked = linked_variant(space, sm, 5, name="Linked")
    ShopVariant.objects.filter(pk=linked.pk).update(reorder_point=4)
    order = make_order(space, sm, linked, 3)
    with patch("apps.shop.reorder.stock_fell") as fell, django_capture_on_commit_callbacks(execute=True):
        shop.sell(order, [(linked, 3)], actor=sm)
    assert fell.call_args_list == []  # a linked variant follows the inventory item's own reorder point
