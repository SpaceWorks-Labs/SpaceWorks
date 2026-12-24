"""Observe availability edges while the availability service holds the product lock."""

from django.db import transaction
from django.utils.translation import gettext

from apps.core.lock_order import lock_makerspaces
from .models import InventoryProduct
from .restock_mark import rearm
from apps.integrations.notifications_research import safe_adapter


STOCK_BUCKETS = (
    "total_quantity", "available_quantity", "reserved_quantity", "issued_quantity",
    "damaged_quantity", "lost_quantity", "needs_fix_quantity",
)


def stock_snapshot(product):
    return {field: getattr(product, field) for field in STOCK_BUCKETS}


def product_stock(makerspace_id, product_ids, *, lock=False):
    products = InventoryProduct.objects.filter(
        makerspace_id=makerspace_id, pk__in=product_ids,
    ).order_by("pk")
    if lock:
        products = products.select_for_update()
    return {product.pk: stock_snapshot(product) for product in products.only(*STOCK_BUCKETS)}


def stock_changes(makerspace_id, before):
    """Compare snapshots while the caller still holds the product locks."""
    after = product_stock(makerspace_id, before)
    return {
        pk: {"product_id": pk, "before": before[pk], "after": buckets}
        for pk, buckets in after.items() if buckets != before[pk]
    }


def save_stock_change(product, *, update_fields):
    point = product.reorder_point
    if "available_quantity" not in update_fields:
        product.save(update_fields=update_fields)
        return
    # Read the committed-before value under the caller's existing row lock. Comparing
    # against the database also handles stale instances and repeated writes in one txn.
    previous = type(product).objects.values_list("available_quantity", flat=True).get(pk=product.pk)
    if product.is_consumable and product.available_quantity < previous:
        from apps.separability.registry import runtime_active

        if runtime_active("shop"):
            from .availability_shop import linked_held
            from .availability_types import InsufficientStock

            if product.available_quantity < linked_held(product.makerspace_id, product.pk):
                raise InsufficientStock(gettext("Quantity adjustment cannot consume stock held for shop checkout."))
    product.save(update_fields=update_fields)
    rearm(product, previous, product.available_quantity, point)
    from .notify_me import availability_rose
    availability_rose(product, previous)
    if not product.is_archived and point > 0 and previous > point >= product.available_quantity:
        notify_low_stock(product)
    if product.is_consumable and point > 0 and previous > product.available_quantity <= point:
        _auto_restock(product)
    if product.available_quantity > previous:
        _waitlist(product)


def _waitlist(product):
    # The loan waitlist (loans.waitlist) offers freed units to the head of the line after
    # commit; the hold it then takes goes back through this same module.
    from apps.hardware_requests.waitlist import stock_rose
    stock_rose(product)


def _auto_restock(product):
    # Lazy and runtime-gated: procurement is separable, inventory is core.
    from apps.separability.registry import runtime_active
    if not runtime_active("procurement"):
        return
    from apps.procurement.auto_drafts import schedule_product
    schedule_product(product.pk)


@safe_adapter
def notify_low_stock(product):
    from .notifications_p2 import notify_stock
    return notify_stock(product)


@transaction.atomic
def observe_stock(makerspace, *, now):
    from apps.makerspaces.local_time import to_local
    from apps.audit.services import record
    from apps.accounts import rbac
    from .models_tracking import InventoryStockSnapshot

    day = to_local(makerspace, now).date()
    lock_makerspaces((makerspace.pk,), role="write")
    products = rbac.scope_for_scheduled_work(
        InventoryProduct.objects.select_for_update().filter(is_archived=False),
        makerspace_id=makerspace.pk,
    )
    count = 0
    for product in products.order_by("pk").iterator(chunk_size=500):
        _, created = InventoryStockSnapshot.objects.get_or_create(
            makerspace=makerspace, product=product, local_day=day,
            defaults={"available": product.available_quantity, "issued": product.issued_quantity,
                      "total": product.total_quantity, "out_of_stock": product.available_quantity <= 0,
                      "below_reorder": product.available_quantity < product.reorder_point},
        )
        count += int(created)
    if count:
        record(None, "inventory.stock_observed", makerspace=makerspace,
               meta={"local_day": day.isoformat(), "product_count": count})
    return count
