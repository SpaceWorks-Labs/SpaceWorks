"""Stock and request-line movements for an evidence-backed return."""

from django.db import connection
from django.utils.translation import gettext

from apps.inventory.availability_quantities import return_to_available
from apps.inventory.availability_quarantine import quarantine_return
from apps.inventory.availability_stock import save_stock_change
from apps.inventory.availability_types import InsufficientStock
from apps.inventory.models import InventoryProduct


def return_items(request, resolutions):
    if not connection.in_atomic_block:
        raise RuntimeError("return_items must be called inside transaction.atomic().")

    items = [resolution["item"] for resolution in resolutions]
    product_ids = [item.product_id for item in items]
    products = {
        product.pk: product
        for product in InventoryProduct.objects.select_for_update()
        .filter(pk__in=product_ids)
        .order_by("pk")
    }

    for resolution in resolutions:
        item = resolution["item"]
        returned = resolution["returned"]
        damaged = resolution["damaged"]
        missing = resolution["missing"]
        quantity = returned + damaged + missing
        if quantity <= 0:
            continue

        product = products[item.product_id]
        if product.issued_quantity < quantity:
            raise InsufficientStock(
                gettext("Insufficient issued stock for product {product_id}: returning {quantity}, issued {issued}.")
                .format(product_id=product.pk, quantity=quantity, issued=product.issued_quantity)
            )

        product.issued_quantity -= quantity
        product.available_quantity += returned
        product.damaged_quantity += damaged
        product.lost_quantity += missing
        save_stock_change(product,
            update_fields=[
                "issued_quantity",
                "available_quantity",
                "damaged_quantity",
                "lost_quantity",
                "updated_at",
            ]
        )

        item.returned_quantity += returned
        item.damaged_quantity += damaged
        item.missing_quantity += missing
        item.save(
            update_fields=[
                "returned_quantity",
                "damaged_quantity",
                "missing_quantity",
            ]
        )


def return_self_checkout_items(request, *, quarantine=False):
    """Return outstanding self-checkout lines, holding reported units for staff."""
    if not connection.in_atomic_block:
        raise RuntimeError("return_self_checkout_items must be called inside transaction.atomic().")
    outstanding_items = {}
    for item in request.items.select_for_update():
        outstanding = item.issued_quantity - item.returned_quantity - item.damaged_quantity - item.missing_quantity
        if outstanding > 0:
            outstanding_items[item] = outstanding
    product_ids = {item.product_id for item in outstanding_items}
    products = InventoryProduct.objects.select_for_update().filter(
        pk__in=product_ids, makerspace_id=request.makerspace_id,
    ).order_by("pk")
    locked_products = {product.pk: product for product in products}
    for item, outstanding in outstanding_items.items():
        product = locked_products[item.product_id]
        item.returned_quantity += outstanding
        if quarantine:
            quarantine_return(product, outstanding)
            item.quarantined_quantity = outstanding
        else:
            return_to_available(product, outstanding)
        item.save(update_fields=["returned_quantity", "quarantined_quantity"])
