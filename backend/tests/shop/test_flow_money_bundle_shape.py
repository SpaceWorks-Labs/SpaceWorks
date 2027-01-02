"""FLOW-MONEY: a kit's parts / bundle mode cannot change while an order that took those parts can still move stock."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.shop.errors import ShopRefused
from apps.shop.models import ShopOrder
from apps.shop.services_catalogue import move_stock, save_product

from .helpers import client, line, product, shop_manager, shop_space, switch

pytestmark = pytest.mark.django_db


def _kit(space, seller):
    _row, part = product(space, seller, name="Board", stock=10)
    _row, other = product(space, seller, name="Cable", stock=10, sku="cable")
    kit = save_product(space, {"kind": "kit", "name": "Starter", "bundle_mode": True, "price": 20,
                               "components": [{"variant_id": part.pk, "quantity": 2}]}, actor=seller)
    move_stock(kit.variants.get(), actor=seller, kind="restock", quantity=3, reason="seed")
    return kit, part, other


def _sell(space, seller, kit):
    response = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/",
                                   {"lines": [line(kit.variants.get(), 1)], "method": "cash"}, format="json")
    assert response.status_code == 201, response.content
    return ShopOrder.objects.get(pk=response.json()["id"])


def test_changing_parts_or_bundle_mode_is_refused_while_a_bundle_order_can_still_be_returned():
    space = shop_space("flow-bundle-a", "shop.bundles", "shop.returns")
    seller = shop_manager(space)
    kit, part, other = _kit(space, seller)
    order = _sell(space, seller, kit)
    assert order.pricing_snapshot["bundles"] is True
    for change in ({"components": [{"variant_id": other.pk, "quantity": 1}]}, {"bundle_mode": False}, {"components": []}):
        with pytest.raises(ShopRefused) as refused:
            save_product(space, change, actor=seller, product=kit)
        assert refused.value.status_code == 409 and refused.value.detail["code"] == "bundle_in_use"
    kit.refresh_from_db()
    assert kit.bundle_mode is True and [c.component_id for c in kit.components.all()] == [part.pk]


def test_unchanged_parts_and_unrelated_edits_stay_allowed_and_a_closed_window_frees_the_kit():
    space = shop_space("flow-bundle-b", "shop.bundles", "shop.returns")
    seller = shop_manager(space)
    kit, part, other = _kit(space, seller)
    order = _sell(space, seller, kit)
    save_product(space, {"name": "Starter kit", "components": [{"variant_id": part.pk, "quantity": 2}]},
                 actor=seller, product=kit)  # same parts: not a shape change
    old = timezone.now() - timedelta(days=400)
    ShopOrder.objects.filter(pk=order.pk).update(status="collected", collected_at=old, paid_at=old)
    save_product(space, {"components": [{"variant_id": other.pk, "quantity": 1}]}, actor=seller, product=kit)
    assert [c.component_id for c in kit.components.all()] == [other.pk]


def test_archiving_a_part_takes_the_kit_off_sale():
    from apps.inventory.availability import shop_sellable
    from apps.shop.services_catalogue import archive_variant

    space = shop_space("flow-bundle-archived", "shop.bundles")
    seller = shop_manager(space)
    kit, part, _other = _kit(space, seller)
    archive_variant(part, actor=seller)
    assert shop_sellable(kit.variants.get(), bundles=True) == 0
    refused = client(seller).post(f"/api/v1/admin/makerspaces/{space.pk}/shop/pos/sale/",
                                  {"lines": [line(kit.variants.get(), 1)], "method": "cash"}, format="json")
    assert refused.status_code == 409 and refused.json()["code"] == "item_unavailable"
