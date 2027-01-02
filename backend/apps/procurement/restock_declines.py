"""Cancelling or deleting an automatic To-Buy draft says "not now" for its stock row (decision 2234)."""
from django.db.models import F

from .models import ToBuyItem


def decline(item):
    """Mark the origin while it is still low; the caller holds the space and item locks and audits the change."""
    from apps.inventory.models import InventoryProduct
    from apps.machines.models import MachineConsumable, MachineConsumablePool

    # A person's own reorder names its creator; only a pool's automatic draft does too.
    automatic = item.created_by_id is None
    for model, pk, stock, point in (
        (InventoryProduct, automatic and item.source_product_id, "available_quantity", "reorder_point"),
        (MachineConsumable, automatic and item.source_consumable_id, "remaining", "low_threshold"),
        (MachineConsumablePool, item.source_pool_id, "remaining_grams", "low_threshold_grams"),
    ):
        if pk:
            model.objects.filter(pk=pk, **{f"{stock}__lte": F(point)}).update(restock_declined=True)


def is_open(item):
    return item.status != ToBuyItem.Status.CANCELLED and item.moved_to_inventory_at is None
