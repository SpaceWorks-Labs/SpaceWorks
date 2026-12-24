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


def _movements(makerspace, archive, kinds):
    from apps.shop.models import ShopStockMovement

    return (ShopStockMovement._base_manager.filter(makerspace_id=makerspace.pk, kind__in=kinds)
            .exclude(pk__in=archive.pks("shop.ShopStockMovement")).order_by())


def _sold_since(makerspace, archive, items):
    """(variant, item id, change) that is certain, and (variant, item ids) that staff must check.

    A movement does not say which stock it took from. It is certain only while the variant
    kept one link and never had stock of its own since the backup.
    """
    from apps.shop.models import ShopVariant

    changes = dict(_movements(makerspace, archive, ("sale", "returned")).values_list("variant").annotate(Sum("quantity")))
    own = set(_movements(makerspace, archive, ("restock", "count", "damage", "internal_use"))
              .values_list("variant", flat=True))
    before = {int(row["pk"]): row["fields"].get("linked_product") for row in archive.rows("shop.ShopVariant")}
    certain, unsure = [], []
    for variant in ShopVariant._base_manager.filter(pk__in=list(changes)).select_related("product").order_by("pk"):
        now = variant.linked_product_id
        then = before.get(variant.pk, now)
        links = {link for link in (then, now) if link in items}
        if not links or not changes[variant.pk]:
            continue
        if then == now and variant.pk not in own:
            certain.append((variant, now, changes[variant.pk]))
        else:
            unsure.append((variant, sorted(links)))
    return certain, unsure


def shop_counts_to_check(makerspace, archive):
    """Shop items linked or unlinked since the backup: nobody can tell which count their sales belong to."""
    if not archive.carries(PRODUCT):
        return []
    items = {int(row["pk"]): row["fields"] for row in archive.rows(PRODUCT)}
    return [{"pk": variant.pk, "name": f"{variant.product.name} - {variant.name}",
             "items": [items[pk]["name"] for pk in links]}
            for variant, links in _sold_since(makerspace, archive, items)[1]]


def shop_sales_reapplied(makerspace, archive):
    """Per restored stock item, what the kept shop movements since the backup do to its count.

    ``change`` is signed; ``missing`` units were sold although the backup's count does not hold them.
    """
    if not archive.carries(PRODUCT):
        return []  # the live count stays, and it knows these sales already
    items = {int(row["pk"]): row["fields"] for row in archive.rows(PRODUCT)}
    changes = defaultdict(int)
    for _variant, product_id, quantity in _sold_since(makerspace, archive, items)[0]:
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
