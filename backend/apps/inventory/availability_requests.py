from apps.inventory.availability_quarantine import unallocated_fix_stock
from apps.inventory.availability_returns import return_items
from apps.inventory.availability_stock import save_stock_change
from django.db import connection
from django.utils.translation import gettext

from apps.hardware_requests.workflow_errors import RequestValidationError

from apps.inventory.availability_types import InsufficientStock, UnitOwnedStock
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode


def reserve_for_request(request):
    if not connection.in_atomic_block:
        raise RuntimeError("reserve_for_request must be called inside transaction.atomic().")

    items = list(request.items.order_by("product_id"))
    product_ids = [item.product_id for item in items]
    products = {
        product.pk: product
        for product in InventoryProduct.objects.select_for_update()
        .filter(pk__in=product_ids)
        .order_by("pk")
    }

    # Aggregate accepted quantity per product (a product may span multiple items).
    required_by_product = {}
    for item in items:
        if item.accepted_quantity > 0:
            required_by_product[item.product_id] = (
                required_by_product.get(item.product_id, 0) + item.accepted_quantity
            )

    for product_id in sorted(required_by_product):
        quantity = required_by_product[product_id]
        product = products[product_id]

        if product.is_archived:
            raise RequestValidationError(
                gettext("{product} was archived. Decline that line before accepting the request.").format(
                    product=product.name,
                ),
                code="product_archived",
            )

        # Individual-asset guard runs UNDER the same row lock as the reservation
        # update, reading the freshly-locked reserved_quantity as the committed
        # baseline. A concurrent accept for the same product blocks on this lock
        # until we commit, then re-reads the incremented baseline and is rejected -
        # closing the check-then-reserve race a standalone pre-check would leave open.
        assert_individual_assets_available(product, quantity)

        if product.available_quantity < quantity:
            raise InsufficientStock(
                f"Insufficient stock for product {product.pk}: "
                f"requested {quantity}, available {product.available_quantity}."
            )

        product.available_quantity -= quantity
        product.reserved_quantity += quantity
        save_stock_change(product,
            update_fields=[
                "available_quantity",
                "reserved_quantity",
                "updated_at",
            ]
        )


def assert_individual_assets_available(product, required_qty, *, available_assets=None):
    """Fail fast when quantity buckets outpace serialized asset rows.

    Individual-mode asset rows only flip AVAILABLE->ISSUED at handover, so a unit
    that is accepted-but-not-yet-issued still leaves its asset row AVAILABLE while
    `reserved_quantity` is incremented. Counting AVAILABLE assets alone would let a
    drifted-high quantity bucket reserve the same physical asset for two requests;
    subtract the already-reserved (committed-but-unissued) units so the available
    physical assets must cover this request PLUS every outstanding reservation."""
    required_qty = int(required_qty)
    if product.tracking_mode != TrackingMode.INDIVIDUAL or required_qty <= 0:
        return

    if available_assets is None:
        available_assets = InventoryAsset.objects.filter(
            product_id=product.pk,
            status=InventoryAsset.Status.AVAILABLE,
        ).count()
    already_reserved = max(int(getattr(product, "reserved_quantity", 0) or 0), 0)
    if available_assets < required_qty + already_reserved:
        raise InsufficientStock(
            f"Insufficient available assets for product {product.pk}: "
            f"requested {required_qty}, already reserved {already_reserved}, "
            f"available assets {available_assets}."
        )


# Dispositions for units rejected as broken at handover.
REJECT_NEEDS_FIX = "needs_fix"  # park on the to-be-fixed shelf (stays in total)
REJECT_REMOVE = "remove"  # scrap it out of inventory entirely (total drops)
REJECT_DAMAGED = "damaged"  # retain a damaged tracked unit and its inventory history


def request_issue_lines(items, rejects_by_item, issue_quantities):
    """Allocate each line's accepted quantity to issue, rejection and release."""
    if set(issue_quantities) - {item.pk for item in items}:
        raise RequestValidationError(gettext("Issue quantities reference an item outside this request."))
    lines = []
    for item in items:
        rejects = rejects_by_item.get(item.pk, {})
        broken = sum(rejects.values())
        sound = item.accepted_quantity - broken
        issued = issue_quantities.get(item.pk, sound)
        if broken > item.accepted_quantity:
            raise RequestValidationError(gettext("Cannot reject more units as broken than were accepted."))
        if not 0 <= issued <= sound:
            raise RequestValidationError(
                gettext("Issue quantity must be between zero and the accepted quantity after rejects."),
                code="invalid_issue_quantity",
            )
        lines.append({"item_id": item.pk, "product_id": item.product_id,
                      "accepted": item.accepted_quantity, "issued": issued,
                      "broken": broken, "released": sound - issued})
    return lines


def issue_items(request, rejects_by_item=None, *, lines=None, rejections=None, asset_moves=()):
    """Move each accepted item out of `reserved`.

    `rejects_by_item` maps HardwareRequestItem.id -> (broken, disposition) for units
    rejected as broken at handover. Broken units leave `reserved`; with disposition
    'needs_fix' they go to the needs-fix shelf (stays within total), with 'remove' they
    are scrapped (total drops). Reviewed issues supply a validated line plan with
    deliberate releases, rejection destinations and the locked serialized units.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("issue_items must be called inside transaction.atomic().")

    rejects_by_item = rejects_by_item or {}
    items = list(request.items.order_by("product_id"))
    product_ids = [item.product_id for item in items]
    products = {
        product.pk: product
        for product in InventoryProduct.objects.select_for_update()
        .filter(pk__in=product_ids)
        .order_by("pk")
    }

    planned = {line["item_id"]: line for line in lines or []}
    for item in items:
        accepted = item.accepted_quantity
        if accepted <= 0:
            continue

        broken, disposition = rejects_by_item.get(item.id, (0, REJECT_NEEDS_FIX))
        broken = max(0, int(broken))
        if broken > accepted:
            raise InsufficientStock(
                f"Cannot reject {broken} as broken: only {accepted} accepted."
            )
        line = planned.get(item.pk)
        issued = line["issued"] if line else accepted - broken
        released = line["released"] if line else 0
        rejected = (rejections.get(item.pk, {}) if line else
                    {REJECT_REMOVE if disposition == REJECT_REMOVE else REJECT_NEEDS_FIX: broken})
        needs_fix = rejected.get(REJECT_NEEDS_FIX, 0)
        removed = rejected.get(REJECT_REMOVE, 0)
        damaged = rejected.get(REJECT_DAMAGED, 0)

        product = products[item.product_id]
        if product.reserved_quantity < accepted:
            raise InsufficientStock(
                f"Insufficient reserved stock for product {product.pk}: "
                f"requested {accepted}, reserved {product.reserved_quantity}."
            )

        product.reserved_quantity -= accepted
        product.issued_quantity += issued
        update_fields = ["reserved_quantity", "issued_quantity", "updated_at"]
        if released:
            product.available_quantity += released
            update_fields.append("available_quantity")
        if removed:
            product.total_quantity -= removed
            update_fields.append("total_quantity")
        if needs_fix:
            product.needs_fix_quantity += needs_fix
            update_fields.append("needs_fix_quantity")
        if damaged:
            product.damaged_quantity += damaged
            update_fields.append("damaged_quantity")
        save_stock_change(product, update_fields=update_fields)

        item.issued_quantity = issued
        item.needs_fix_quantity = needs_fix
        item.save(update_fields=["issued_quantity", "needs_fix_quantity"])

    for asset, status in asset_moves:
        asset.status = status
        asset.save(update_fields=["status", "updated_at"])


def _refuse_unit_owned(locked):
    """An individual item's buckets are rebuilt from its units, so a count move would be erased (decision 1091)."""
    if locked.tracking_mode == TrackingMode.INDIVIDUAL:
        raise UnitOwnedStock(
            f"Product {locked.pk} is individually tracked: move a specific unit to or from the fix shelf instead."
        )


def repair_from_needs_fix(product, quantity):
    """Move repaired units off the to-be-fixed shelf back into available stock."""
    if not connection.in_atomic_block:
        raise RuntimeError("repair_from_needs_fix must be called inside transaction.atomic().")
    locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)
    _refuse_unit_owned(locked)
    available = unallocated_fix_stock(locked)
    if quantity <= 0 or available < quantity:
        raise InsufficientStock(
            gettext("Cannot repair {quantity}: only {available} unallocated units on the shelf.").format(
                quantity=quantity, available=available)
        )
    locked.needs_fix_quantity -= quantity
    locked.available_quantity += quantity
    save_stock_change(locked, update_fields=["needs_fix_quantity", "available_quantity", "updated_at"])
    return locked

def move_available_to_needs_fix(product, quantity):
    """Move available units out of circulation onto the to-be-fixed shelf."""
    if not connection.in_atomic_block:
        raise RuntimeError("move_available_to_needs_fix must be called inside transaction.atomic().")
    locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)
    _refuse_unit_owned(locked)
    if quantity <= 0 or locked.available_quantity < quantity:
        raise InsufficientStock(
            f"Cannot move {quantity}: only {locked.available_quantity} available."
        )
    locked.available_quantity -= quantity
    locked.needs_fix_quantity += quantity
    save_stock_change(locked, update_fields=["available_quantity", "needs_fix_quantity", "updated_at"])
    return locked

def scrap_from_needs_fix(product, quantity):
    """Remove unrepairable units from the to-be-fixed shelf and from inventory (total drops)."""
    if not connection.in_atomic_block:
        raise RuntimeError("scrap_from_needs_fix must be called inside transaction.atomic().")
    locked = InventoryProduct.objects.select_for_update().get(pk=product.pk)
    _refuse_unit_owned(locked)
    available = unallocated_fix_stock(locked)
    if quantity <= 0 or available < quantity:
        raise InsufficientStock(
            gettext("Cannot scrap {quantity}: only {available} unallocated units on the shelf.").format(
                quantity=quantity, available=available)
        )
    locked.needs_fix_quantity -= quantity
    locked.total_quantity -= quantity
    save_stock_change(locked, update_fields=["needs_fix_quantity", "total_quantity", "updated_at"])
    return locked

