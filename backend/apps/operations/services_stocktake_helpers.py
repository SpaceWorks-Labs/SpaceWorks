from collections import Counter

from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.boxes.models import Box
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.operations.models import (
    InventoryAdjustment,
    StocktakeLedgerEntry,
    StocktakeLine,
)


class StocktakeLineSkipped(Exception):
    def __init__(self, code, reason):
        super().__init__(reason)
        self.code = code


def _product_expected(product, condition):
    if condition == StocktakeLine.Condition.AVAILABLE:
        # Decision 1138: units held by an accepted request are still on the shelf, so a faithful shelf count
        # expects available + reserved. The variance is applied to the available bucket only (never double counts).
        return product.available_quantity + product.reserved_quantity
    if condition == StocktakeLine.Condition.DAMAGED:
        return product.damaged_quantity
    if condition == StocktakeLine.Condition.LOST:
        return product.lost_quantity
    return 0


def _asset_bucket(status):
    return {
        InventoryAsset.Status.AVAILABLE: StocktakeLedgerEntry.Bucket.AVAILABLE,
        InventoryAsset.Status.DAMAGED: StocktakeLedgerEntry.Bucket.DAMAGED,
        InventoryAsset.Status.LOST: StocktakeLedgerEntry.Bucket.LOST,
    }.get(status)


def _asset_count(asset, counted_quantity, condition):
    """The condition and the expected quantity of a unit's count line.

    screens-02a-r2 F5: a missing unit is written off whatever condition was picked, so its line speaks about the
    status in the records, and any unit that was not already lost was expected. Otherwise a missing damaged unit
    showed no variance and asked for no approval. Keeping the recorded status also lets the check before applying
    see that the unit changed after it was counted.
    """
    bucket = _asset_bucket(asset.status)
    if counted_quantity == 0:
        return bucket, 0 if bucket == StocktakeLedgerEntry.Bucket.LOST else 1
    return condition, 1 if bucket == condition else 0


def _asset_new_status(line):
    if line.counted_quantity == 0:
        return InventoryAsset.Status.LOST
    if line.condition == StocktakeLine.Condition.DAMAGED:
        return InventoryAsset.Status.DAMAGED
    if line.condition == StocktakeLine.Condition.LOST:
        return InventoryAsset.Status.LOST
    return InventoryAsset.Status.AVAILABLE


def _refuse_product_count_on_individual(product):
    """Decision 1091(a): an individual item's counts are its units, so a product-level count line would
    apply a bucket delta with no unit behind it. Refuse before any adjustment; count the units instead."""
    if product is not None and product.tracking_mode == TrackingMode.INDIVIDUAL:
        from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
        raise TrackingConversionRefused(
            "count_individual_by_unit",
            gettext("This item is individually tracked: count its units (scan or select each unit) instead of the item total."),
        )


def _validate_line_scope(stocktake, line):
    if bool(line.product_id) == bool(line.asset_id):
        raise ValidationError(gettext("Provide exactly one of product or asset."))
    if line.product_id and line.product.makerspace_id != stocktake.makerspace_id:
        raise ValidationError(gettext("Stocktake line product belongs to another makerspace."))
    if line.asset_id:
        if line.asset.makerspace_id != stocktake.makerspace_id:
            raise ValidationError(gettext("Stocktake line asset belongs to another makerspace."))
        product = InventoryProduct.objects.filter(
            pk=line.asset.product_id, makerspace_id=stocktake.makerspace_id,
        ).first()
        if product is None:
            raise ValidationError(gettext("Stocktake line product belongs to another makerspace."))
        line.asset.product = product
        _validate_asset_quantity(line.counted_quantity)
    if line.container_id and (line.container is None or line.container.makerspace_id != stocktake.makerspace_id):
        raise ValidationError(gettext("Stocktake line container belongs to another makerspace."))
    _validate_line_container(stocktake, line.container)
    _validate_item_container(stocktake, line.container, product=line.product, asset=line.asset)
    if line.product_id:
        _refuse_product_count_on_individual(line.product)


def _validate_line_container(stocktake, container):
    if not stocktake.container_id:
        return
    # Container-scoped stocktakes are exact: child boxes are out of scope unless
    # they are counted by their own stocktake scoped to that child box.
    if container is None or container.pk != stocktake.container_id:
        raise ValidationError({"container_id": gettext("Count line must match the stocktake container.")})


def _validate_item_container(stocktake, container, *, product=None, asset=None):
    scope = stocktake.container or container
    if scope is None:
        return
    if product is not None and product.box_id != scope.id:
        raise ValidationError({"product_id": gettext("Product is outside the stocktake container.")})
    if asset is not None and asset.box_id != scope.id:
        raise ValidationError({"asset_id": gettext("Asset is outside the stocktake container.")})


def _second_count_refusal(box_label=""):
    """An item has one stock figure, not one per container, so two lines for it would each expect the whole stock."""
    detail = gettext("This item is already counted in {container}. Remove that line and enter the total for all places.").format(
        container=box_label) if box_label else gettext(
        "This item is already counted. Remove that line and enter the total for all places.")
    return ValidationError({"detail": detail, "code": "already_counted"})


def _counted_twice(lines):
    """The ids of the lines whose item was counted more than once in the same condition (screens-02a-r3 F2).

    Applying only one of them would take the units in the other places off the books, so none is applied.
    """
    seen = Counter((line.product_id, line.condition) for line in lines if line.product_id)
    return {line.pk for line in lines if line.product_id and seen[line.product_id, line.condition] > 1}


def _lines_not_applied(lines, changed):
    """The lines of an applied count that were skipped (screens-02a-r4 F3). `changed` holds the lines with a stock change.

    A line without a variance has nothing to change, unless its item was counted twice: then its figure was no total.
    """
    lines = list(lines)
    twice = _counted_twice(lines)
    return [line.pk for line in lines if line.pk not in changed and (line.variance_quantity or line.pk in twice)]


def _refuse_counted_twice(line, twice):
    if line.pk in twice:
        raise StocktakeLineSkipped("counted_twice", gettext(
            "{item} was counted more than once in this count, so its stock was not changed. "
            "Count it again and enter the total for all places.").format(item=line.product.name))


def _reject_duplicate_line(actor, stocktake, product, asset, condition):
    lines = StocktakeLine.objects.filter(stocktake=stocktake)
    if asset is not None:
        if lines.filter(asset=asset).exists():
            raise ValidationError(gettext("Asset has already been counted in this stocktake."))
        return
    first = lines.filter(product=product, condition=condition).order_by("pk").first()
    if first is not None:
        # The container is named only to someone who may count in it.
        named = rbac.scope_by_action(actor, rbac.Action.EDIT_INVENTORY, Box.objects.filter(pk=first.container_id))
        raise _second_count_refusal(named.values_list("label", flat=True).first() or "")


def _validate_line_fresh(line):
    if line.condition == StocktakeLine.Condition.UNKNOWN:
        return
    if line.asset_id:
        if _asset_bucket(line.asset.status) is None:
            raise StocktakeLineSkipped(
                "asset_not_stocktakeable",
                gettext("Stocktake line asset is no longer stocktakeable; recount before applying."),
            )
        condition, current = _asset_count(line.asset, line.counted_quantity, line.condition)
        if condition != line.condition:
            raise StocktakeLineSkipped("stale_count", gettext("Stocktake line is stale; recount before applying."))
    else:
        current = _product_expected(line.product, line.condition)
    if current != line.expected_quantity:
        raise StocktakeLineSkipped("stale_count", gettext("Stocktake line is stale; recount before applying."))


def _validate_asset_quantity(counted_quantity):
    if counted_quantity not in (0, 1):
        raise ValidationError({"counted_quantity": gettext("Asset stocktake counts must be 0 or 1.")})


def _refuse_scanned_unit_as_lost(line):
    """screens-02a F1: a unit scanned in this count is on the shelf, so applying the count may not write it off."""
    if _asset_new_status(line) == InventoryAsset.Status.LOST:
        raise ValidationError({
            "detail": gettext("This unit was scanned in this count, so it cannot be recorded as missing or lost."),
            "code": "scanned_unit_not_lost",
        })


def _validate_asset_count(asset, counted_quantity):
    _validate_asset_quantity(counted_quantity)
    if _asset_bucket(asset.status) is None:
        raise ValidationError(
            {"asset_id": gettext("Only available, damaged, or lost assets can be stocktaken.")}
        )


def _ledger_entries_for_line(actor, stocktake, line):
    if line.condition == StocktakeLine.Condition.UNKNOWN:
        raise ValidationError(gettext("Unknown stocktake condition cannot be applied."))
    if line.asset_id:
        return _asset_ledger_entries(actor, stocktake, line)
    if line.variance_quantity == 0:
        return []
    return [
        _create_ledger_entry(
            actor,
            stocktake,
            line,
            bucket=line.condition,
            delta=line.variance_quantity,
        )
    ]


def _asset_ledger_entries(actor, stocktake, line):
    asset = line.asset
    old_status = asset.status
    new_status = _asset_new_status(line)
    entries = []
    old_bucket = _asset_bucket(old_status)
    new_bucket = _asset_bucket(new_status)
    if old_bucket == new_bucket:
        asset.status = new_status
        asset.save(update_fields=["status", "updated_at"])
        return entries
    if old_bucket:
        entries.append(_create_ledger_entry(actor, stocktake, line, bucket=old_bucket, delta=-1, old_status=old_status, new_status=new_status))
    if new_bucket:
        entries.append(_create_ledger_entry(actor, stocktake, line, bucket=new_bucket, delta=1, old_status=old_status, new_status=new_status))
    asset.status = new_status
    asset.save(update_fields=["status", "updated_at"])
    return entries


def _create_ledger_entry(actor, stocktake, line, *, bucket, delta, old_status="", new_status=""):
    return StocktakeLedgerEntry.objects.create(
        makerspace=stocktake.makerspace,
        stocktake=stocktake,
        line=line,
        product=line.product or (line.asset.product if line.asset_id else None),
        asset=line.asset,
        bucket=bucket,
        delta=delta,
        old_asset_status=old_status,
        new_asset_status=new_status,
        reason=f"Stocktake #{stocktake.id}: {line.notes}".strip(),
        created_by=actor,
    )


def _apply_ledger_entries(entries):
    for entry in entries:
        product = InventoryProduct.objects.select_for_update().get(pk=entry.product_id)
        kwargs = {}
        if entry.bucket == StocktakeLedgerEntry.Bucket.AVAILABLE:
            kwargs["delta_available"] = entry.delta
        elif entry.bucket == StocktakeLedgerEntry.Bucket.DAMAGED:
            kwargs["delta_damaged"] = entry.delta
        elif entry.bucket == StocktakeLedgerEntry.Bucket.LOST:
            kwargs["delta_lost"] = entry.delta
        try:
            availability.apply_stocktake_delta(product, **kwargs)
        except availability.InsufficientStock as exc:
            raise StocktakeLineSkipped(
                "stock_unavailable",
                gettext("Stocktake adjustment exceeds the stock that can be changed."),
            ) from exc


def _record_adjustment(actor, stocktake, line, entries):
    if not entries:
        return
    deltas = {entry.bucket: entry.delta for entry in entries}
    InventoryAdjustment.objects.create(
        makerspace=stocktake.makerspace,
        stocktake=stocktake,
        product=line.product or (line.asset.product if line.asset_id else None),
        asset=line.asset,
        delta_available=deltas.get(StocktakeLedgerEntry.Bucket.AVAILABLE, 0),
        delta_damaged=deltas.get(StocktakeLedgerEntry.Bucket.DAMAGED, 0),
        delta_lost=deltas.get(StocktakeLedgerEntry.Bucket.LOST, 0),
        reason=f"Stocktake #{stocktake.id}: {line.notes}".strip(),
        created_by=actor,
    )
