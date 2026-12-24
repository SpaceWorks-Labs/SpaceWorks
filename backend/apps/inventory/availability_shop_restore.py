"""Shop stock after a one-space restore (decision 2239); only ``apps.backup`` calls this.

The shop's orders and stock movements stay live while the inventory goes back to the
backup, so two counts would be wrong: a variant linked to an item that no longer exists,
and an item whose count forgets what the shop sold since. Both are put right here, inside
the restore's own transaction, because this module owns every quantity.
"""

from django.db import transaction
from django.utils import timezone


@transaction.atomic
def unlink_variants(variant_ids):
    """The variants stop drawing on inventory: their open checkout holds go first.

    A linked variant never has stock of its own, so without the link nothing may stay held
    (``shop_variant_held_within_stock``). Returns how many holds were released.
    """
    from apps.shop.models import ShopCheckoutHold, ShopVariant

    ids = list(ShopVariant._base_manager.select_for_update().filter(pk__in=variant_ids).order_by("pk")
               .values_list("pk", flat=True))
    released = ShopCheckoutHold._base_manager.filter(variant_id__in=ids, released_at__isnull=True).update(
        released_at=timezone.now(), release_reason=ShopCheckoutHold.Reason.CANCELLED)
    ShopVariant._base_manager.filter(pk__in=ids).update(held=0, linked_product=None)
    return released


@transaction.atomic
def reapply_shop_movements(product_id, delta, *, actor, reason):
    """Take what the shop sold (or got back) since the backup off the restored count.

    Never below zero. Returns the units that could not be taken. No low-stock notice is
    sent: the count only returns to what it already was.
    """
    from apps.audit import services as audit
    from apps.inventory.models import InventoryProduct
    from apps.operations.models import InventoryAdjustment

    product = InventoryProduct._base_manager.select_for_update().get(pk=product_id)
    applied = max(delta, -product.available_quantity)
    if applied:
        InventoryProduct._base_manager.filter(pk=product_id).update(
            available_quantity=product.available_quantity + applied, total_quantity=product.total_quantity + applied)
        InventoryAdjustment.objects.create(makerspace_id=product.makerspace_id, product=product,
                                           delta_available=applied, reason=reason, created_by=actor)
        audit.record(actor, "inventory.quantity_adjusted", makerspace=product.makerspace, target=product,
                     meta={"delta_available": applied, "delta_damaged": 0, "delta_lost": 0, "reason": reason})
    return applied - delta
