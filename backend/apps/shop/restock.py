"""A To-Buy row the shop raised, marked bought: its units go on the shop shelf, exactly once.

Called by L12's bought flow (`procurement.services_bought`) inside its transaction, after
the expense is in the ledger. The quantity is the To-Buy row's; the stock moves through the
availability module (`restock`), and `moved_to_inventory_at` is the idempotency marker.
"""

from django.utils.translation import gettext
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces


def restock_from_to_buy(actor, item):
    from apps.inventory.availability import restock_shop
    from apps.procurement.models import ToBuyItem

    from .models import ShopProduct, ShopVariant

    lock_makerspaces((item.makerspace_id,), role="write")
    locked = ToBuyItem.objects.select_for_update().get(pk=item.pk, makerspace_id=item.makerspace_id)
    if locked.moved_to_inventory_at is not None:
        raise ValidationError({"detail": gettext("This item has already been put on the shelf.")})
    variants = ShopVariant.objects.filter(pk=locked.source_shop_variant_id, makerspace_id=locked.makerspace_id)
    product = ShopProduct.objects.select_for_update().filter(
        makerspace_id=locked.makerspace_id, pk__in=variants.values("product_id"),
    ).first()
    variant = variants.select_for_update().first() if product is not None else None
    if (variant is None or variant.linked_product_id or variant.archived_at or not variant.is_active
            or product.archived_at or not product.is_active):
        audit.record(actor, "procurement.restock_skipped", makerspace=locked.makerspace, target=locked,
                     meta={"reason": "shop_origin_unavailable", "quantity": locked.quantity})
        return None
    row = restock_shop(variant, int(locked.quantity), actor=actor, reason=f"To-Buy #{locked.pk} bought")
    locked.moved_to_inventory_at = timezone.now()
    locked.save(update_fields=["moved_to_inventory_at", "updated_at"])
    audit.record(actor, "shop.stock_restocked", makerspace=locked.makerspace, target=row, meta={
        "variant_id": row.pk, "kind": "restock", "quantity": int(locked.quantity), "on_hand": row.on_hand,
        "to_buy_item_id": locked.pk})
    return row
