from apps.core.lock_order import lock_makerspaces
from apps.inventory.availability_stock import save_stock_change
from django.db import connection, transaction
from django.utils.translation import gettext

from apps.inventory.models import InventoryProduct, TrackingMode
from apps.inventory.availability_types import (
    MAX_STOCK_QUANTITY, MAX_STORED_STOCK_QUANTITY, InsufficientStock, StaleStockCount, UnitOwnedStock,
)


def check_expected_counts(product, expected_counts):
    """Compare a client's counts with the product already held under the row lock."""
    for bucket, expected in (expected_counts or {}).items():
        if getattr(product, f"{bucket}_quantity") != expected:
            raise StaleStockCount(gettext("Stock changed since it was displayed. Refresh and try again."))


def adjust_quantities(
    product, *, delta_available, delta_damaged, delta_lost, reason, actor,
    expected_counts=None, _return_adjustment=False, require_quantity_tracking=False,
):
    """Apply signed deltas to a product's available/damaged/lost buckets, recompute
    total, record an InventoryAdjustment, and audit. Row-locked; refuses to make any
    bucket negative (raises InsufficientStock)."""
    if any(abs(delta) > MAX_STOCK_QUANTITY for delta in (delta_available, delta_damaged, delta_lost)):
        raise InsufficientStock(gettext("Quantity adjustment is out of range."))
    with transaction.atomic():
        lock_makerspaces((product.makerspace_id,), role="write")
        locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)
        if require_quantity_tracking and locked.tracking_mode == TrackingMode.INDIVIDUAL:
            raise UnitOwnedStock(gettext("Individually tracked items change through their units, not count adjustments."))
        check_expected_counts(locked, expected_counts)
        available = locked.available_quantity + delta_available
        damaged = locked.damaged_quantity + delta_damaged
        lost = locked.lost_quantity + delta_lost
        if available < 0 or damaged < 0 or lost < 0:
            raise InsufficientStock(
                "Quantity adjustment cannot make a bucket negative."
            )

        locked.available_quantity = available
        locked.damaged_quantity = damaged
        locked.lost_quantity = lost
        locked.total_quantity = (
            locked.available_quantity
            + locked.reserved_quantity
            + locked.issued_quantity
            + locked.damaged_quantity
            + locked.lost_quantity
            + locked.needs_fix_quantity
        )
        if locked.total_quantity > MAX_STORED_STOCK_QUANTITY:
            raise InsufficientStock(gettext("The resulting stock total is too large."))
        save_stock_change(locked,
            update_fields=[
                "available_quantity",
                "damaged_quantity",
                "lost_quantity",
                "total_quantity",
                "updated_at",
            ]
        )

        from apps.audit import services as audit
        from apps.operations.models import InventoryAdjustment

        adjustment = InventoryAdjustment.objects.create(
            makerspace=locked.makerspace,
            product=locked,
            delta_available=delta_available,
            delta_damaged=delta_damaged,
            delta_lost=delta_lost,
            reason=reason,
            created_by=actor,
        )
        audit.record(
            actor,
            "inventory.quantity_adjusted",
            makerspace=locked.makerspace,
            target=locked,
            meta={
                "delta_available": delta_available,
                "delta_damaged": delta_damaged,
                "delta_lost": delta_lost,
                "reason": reason,
            },
        )
    return (locked, adjustment) if _return_adjustment else locked


def consume_available(product, quantity, reason, actor):
    """Consume whole units from available inventory through the adjustment ledger."""
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise InsufficientStock("Consumption quantity must be a positive integer.")
    return adjust_quantities(
        product,
        delta_available=-quantity,
        delta_damaged=0,
        delta_lost=0,
        reason=reason,
        actor=actor,
    )


def consume_available_with_adjustment(product, quantity, reason, actor):
    """Use the same quantity owner and return its canonical adjustment for an idempotency receipt."""
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
        raise InsufficientStock("Consumption quantity must be a positive integer.")
    return adjust_quantities(product, delta_available=-quantity, delta_damaged=0, delta_lost=0,
                             reason=reason, actor=actor, _return_adjustment=True)


def issue_available(product, quantity):
    """Move `quantity` of a single product straight from available -> issued.

    The no-reservation flows (public self-checkout, admin direct handout) never go
    through accept/reserve, so they skip the reserved bucket. The caller must
    already hold a row lock on `product` (select_for_update) inside an atomic
    block; centralizing the math here keeps the never-below-zero invariant in one
    place instead of being open-coded in each workflow."""
    if not connection.in_atomic_block:
        raise RuntimeError("issue_available must be called inside transaction.atomic().")
    if type(quantity) is not int or quantity < 0:
        raise InsufficientStock(gettext("Issue quantity must be a nonnegative integer."))
    if product.available_quantity < quantity:
        raise InsufficientStock(
            f"Insufficient stock for product {product.pk}: "
            f"requested {quantity}, available {product.available_quantity}."
        )
    product.available_quantity -= quantity
    product.issued_quantity += quantity
    save_stock_change(product, update_fields=["available_quantity", "issued_quantity", "updated_at"])


def return_to_available(product, quantity):
    """Move `quantity` of a single product back from issued -> available.

    Mirror of `issue_available` for the no-reservation return paths. Same locking
    contract as above."""
    if not connection.in_atomic_block:
        raise RuntimeError("return_to_available must be called inside transaction.atomic().")
    if type(quantity) is not int or quantity < 0:
        raise InsufficientStock(gettext("Return quantity must be a nonnegative integer."))
    if product.issued_quantity < quantity:
        raise InsufficientStock(
            f"Insufficient issued stock for product {product.pk}: "
            f"returning {quantity}, issued {product.issued_quantity}."
        )
    product.issued_quantity -= quantity
    product.available_quantity += quantity
    save_stock_change(product, update_fields=["issued_quantity", "available_quantity", "updated_at"])


from .availability_transfers import apply_stocktake_delta, transfer_available_quantity
