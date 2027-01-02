"""FLOW-MONEY: a variant's stock source cannot be changed while checkouts hold units of it."""

from decimal import Decimal

import pytest

from apps.inventory.models import InventoryProduct
from apps.shop.errors import ShopRefused
from apps.shop.models import ShopVariant
from apps.shop.services_catalogue import save_product

from .helpers import shop_manager, shop_space

pytestmark = pytest.mark.django_db


def _consumable(space, name):
    return InventoryProduct.objects.create(makerspace=space, name=name, is_consumable=True, available_quantity=10,
                                           total_quantity=10, unit_cost=Decimal("2.50"), cost_currency="INR",
                                           cost_unit="count")


def _variant(space, seller, item):
    row = save_product(space, {"name": "Resin bottle", "variants": [
        {"name": "1 L", "price": 30, "linked_product_id": item.pk}]}, actor=seller)
    return row, row.variants.get()


def _change(space, seller, row, variant, target):
    return save_product(space, {"variants": [{"id": variant.pk, "linked_product_id": target}]}, actor=seller, product=row)


def test_unlinking_or_repointing_with_live_holds_is_a_typed_409_and_changes_nothing():
    space = shop_space("flow-link-a", "shop.consumable_link", "inventory.consumables")
    seller = shop_manager(space)
    first, second = _consumable(space, "Resin"), _consumable(space, "Glue")
    row, variant = _variant(space, seller, first)
    ShopVariant.objects.filter(pk=variant.pk).update(held=2)
    for target in (None, second.pk):
        with pytest.raises(ShopRefused) as refused:
            _change(space, seller, row, variant, target)
        assert refused.value.status_code == 409 and refused.value.detail["code"] == "link_held"
    variant.refresh_from_db()
    assert variant.linked_product_id == first.pk and variant.on_hand == 0


def test_the_same_link_is_not_a_change_and_an_idle_variant_can_be_unlinked():
    space = shop_space("flow-link-b", "shop.consumable_link", "inventory.consumables")
    seller = shop_manager(space)
    first = _consumable(space, "Resin")
    row, variant = _variant(space, seller, first)
    ShopVariant.objects.filter(pk=variant.pk).update(held=2)
    _change(space, seller, row, variant, first.pk)  # unchanged link: fine even with holds
    ShopVariant.objects.filter(pk=variant.pk).update(held=0)
    _change(space, seller, row, variant, None)
    variant.refresh_from_db()
    assert variant.linked_product_id is None
