"""Stock held for an unresolved self-checkout return report."""

from django.db import connection
from django.db.models import Sum
from django.utils.translation import gettext

from apps.inventory.availability_stock import save_stock_change
from apps.inventory.availability_types import InsufficientStock
from apps.inventory.models import InventoryAsset, InventoryProduct


def quarantine_return(product, quantity):
    """Move issued stock to needs-fix under the caller's product row lock."""
    if not connection.in_atomic_block:
        raise RuntimeError("quarantine_return must be called inside transaction.atomic().")
    if type(quantity) is not int or quantity <= 0 or product.issued_quantity < quantity:
        raise InsufficientStock(gettext("Insufficient issued stock to quarantine this return."))
    product.issued_quantity -= quantity
    product.needs_fix_quantity += quantity
    save_stock_change(product, update_fields=["issued_quantity", "needs_fix_quantity", "updated_at"])


def settle_report_quantity(item, quantity, outcome):
    """Settle one report line under row locks, leaving other reports' units held."""
    target = {"needs_fix": "needs_fix_quantity", "damaged": "damaged_quantity", "missing": "lost_quantity"}
    if outcome not in {*target, "no_issue"}:
        raise InsufficientStock(gettext("Unsupported triage inventory outcome."))
    if not connection.in_atomic_block:
        raise RuntimeError("settle_report_quantity must be called inside transaction.atomic().")
    if type(quantity) is not int or quantity < 0 or (outcome == "no_issue" and quantity):
        raise InsufficientStock(gettext("Insufficient quarantined stock to settle this report."))
    held = item.quarantined_quantity
    released = held - quantity
    product = InventoryProduct.objects.select_for_update().get(
        pk=item.product_id, makerspace_id=item.request.makerspace_id,
    )
    if held > product.needs_fix_quantity or released < 0:
        raise InsufficientStock(gettext("Insufficient quarantined stock to settle this report."))
    buckets = ("needs_fix_quantity", "available_quantity", "damaged_quantity", "lost_quantity")
    before = {field: getattr(product, field) for field in buckets}
    fields = ["needs_fix_quantity", "available_quantity", "updated_at"]
    product.needs_fix_quantity -= held
    product.available_quantity += released
    if quantity:
        bucket = target[outcome]
        setattr(product, bucket, getattr(product, bucket) + quantity)
        if bucket not in fields:
            fields.append(bucket)
    save_stock_change(product, update_fields=fields)
    return {"before": before, "after": {field: getattr(product, field) for field in buckets}}


def settle_report_line(item, outcome, quantity):
    fields = ["quarantined_quantity"]
    item.quarantined_quantity = 0
    if quantity and outcome in {"damaged", "missing"}:
        bucket = "damaged_quantity" if outcome == "damaged" else "missing_quantity"
        item.returned_quantity -= quantity
        setattr(item, bucket, getattr(item, bucket) + quantity)
        fields.extend(["returned_quantity", bucket])
    item.save(update_fields=fields)


def unallocated_fix_stock(product):
    """Repair and scrap can only take fix-shelf stock outside a report's hold."""
    from apps.hardware_requests.models import HardwareRequestItem

    held = HardwareRequestItem.objects.filter(
        product=product, request__makerspace_id=product.makerspace_id,
        quarantined_quantity__gt=0,
    ).aggregate(total=Sum("quarantined_quantity"))["total"] or 0
    return product.needs_fix_quantity - held


def assert_asset_not_quarantined(asset):
    from apps.hardware_requests.models import PublicProblemReport

    if asset.status == InventoryAsset.Status.MAINTENANCE and PublicProblemReport.objects.filter(
        makerspace_id=asset.makerspace_id, resolved_at__isnull=True,
        loan__asset_ids__contains=[asset.pk],
        request__items__product_id=asset.product_id,
        request__items__quarantined_quantity__gt=0,
    ).exists():
        raise InsufficientStock(gettext("This unit is awaiting problem-report triage."))
