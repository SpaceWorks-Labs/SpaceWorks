from datetime import timedelta

import pytest
from django.utils import timezone

from apps.inventory.availability import adjust_quantities
from apps.inventory.availability_shop import hold_for_checkout, sell
from apps.inventory.availability_types import InsufficientStock
from apps.shop.models import ShopOrder

from .helpers import shop_manager, shop_space
from .test_consumable_costs import _linked


@pytest.mark.django_db
def test_inventory_adjustment_leaves_linked_stock_for_pending_shop_checkouts():
    space = shop_space("inventory-linked-hold", "shop.consumable_link", "inventory.consumables")
    seller = shop_manager(space)
    item, variant = _linked(space, seller, stock=10)
    order = ShopOrder.objects.create(makerspace=space, pickup_code="HOLD-1", currency="INR")
    hold_for_checkout(order, [(variant, 7)], expires_at=timezone.now() + timedelta(minutes=15))

    with pytest.raises(InsufficientStock):
        adjust_quantities(item, delta_available=-4, delta_damaged=4, delta_lost=0, reason="damage", actor=seller)
    item.refresh_from_db()
    variant.refresh_from_db()
    assert (item.available_quantity, item.damaged_quantity, variant.held) == (10, 0, 7)

    adjust_quantities(item, delta_available=-3, delta_damaged=3, delta_lost=0, reason="damage", actor=seller)
    sell(order, [(variant, 7)], actor=seller)
    item.refresh_from_db()
    variant.refresh_from_db()
    assert (item.available_quantity, item.damaged_quantity, variant.held) == (0, 3, 0)
