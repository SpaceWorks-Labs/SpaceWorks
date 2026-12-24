"""The shop's side of a restored inventory: what is unlinked and what is sold again (decision 2239)."""

from collections import defaultdict

from django.db.models import Sum
from django.utils.translation import gettext

PRODUCT = "inventory.InventoryProduct"


def variants_unlinked(outcome):
    """Shop variants whose stock item is newer than the backup, with what their open checkouts hold."""
    from apps.shop.models import ShopVariant

    rows = ShopVariant._base_manager.filter(
        pk__in=outcome.nulled.get("shop.ShopVariant.linked_product", ())).select_related("product").order_by("pk")
    return [{"pk": row.pk, "name": f"{row.product.name} - {row.name}", "held": row.held} for row in rows]


def shop_sales_reapplied(makerspace, archive):
    """Per restored stock item, what the kept shop movements since the backup do to its count.

    ``change`` is signed; ``missing`` units were sold although the backup's count does not hold them.
    """
    from apps.shop.models import ShopStockMovement

    if not archive.carries(PRODUCT):
        return []  # the live count stays, and it knows these sales already
    items = {int(row["pk"]): row["fields"] for row in archive.rows(PRODUCT)}
    changes = defaultdict(int)
    movements = (ShopStockMovement._base_manager
                 .filter(makerspace_id=makerspace.pk, kind__in=("sale", "returned"), variant__linked_product__in=items)
                 .exclude(pk__in=archive.pks("shop.ShopStockMovement"))
                 .order_by().values_list("variant__linked_product").annotate(Sum("quantity")))
    for product_id, quantity in movements:
        changes[product_id] += quantity
    rows = []
    for product_id, change in sorted(changes.items()):
        backup = int(items[product_id]["available_quantity"])
        if change:
            rows.append({"pk": product_id, "name": items[product_id]["name"], "backup": backup, "change": change,
                         "after": max(backup + change, 0), "missing": max(-(backup + change), 0)})
    return rows


def reapply(rows):
    from apps.inventory.availability_shop_restore import reapply_shop_movements

    for row in rows:
        row["missing"] = reapply_shop_movements(
            row["pk"], row["change"], actor=None, reason=gettext("Shop sales after the restored backup"))
    return rows
