"""Explicit, audited quantity <-> individual conversion (decision 1091).

A tracking mode is never a side effect of a field PATCH or a QR assignment. This is the only place it
changes on an existing product, and it keeps the availability invariants:

* quantity -> individual creates exactly ``total_quantity`` units (all in stock, no QR yet) in one
  transaction, so units == total holds the moment the mode flips.
* individual -> quantity needs every unit on the shelf; the unit rows are retired (never deleted) and
  their active QR codes revoked, so loans, scans, evidence and audit stay readable.

Buckets are rewritten only through ``save_stock_change`` and read back from the unit rows; the
availability module stays the sole owner of quantity math.
"""

from django.db import transaction
from django.utils.translation import gettext

from apps.audit import services as audit
from apps.boxes.models import QrCode
from apps.boxes.services import revoke_qr_code
from apps.inventory.availability_assets import reconcile_individual_product_from_assets
from apps.inventory.availability_stock import save_stock_change
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused, conversion_blockers
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module_locked



def _unit_tags(product, count):
    taken = set(InventoryAsset.objects.filter(makerspace_id=product.makerspace_id, asset_tag__startswith=f"{product.pk}-")
                .values_list("asset_tag", flat=True))
    tags, number = [], 1
    while len(tags) < count:
        tag = f"{product.pk}-{number:04d}"
        if tag not in taken:
            tags.append(tag)
        number += 1
    return tags


def add_units(product, count):
    """Create ``count`` in-stock units on a locked individual product and rebuild its buckets from them."""
    limits.check_quota(product.makerspace, "assets", adding=count)
    InventoryAsset.objects.bulk_create([
        InventoryAsset(makerspace_id=product.makerspace_id, product=product, box_id=product.box_id,
                       asset_tag=tag, notes=f"{product.name} #{index}")
        for index, tag in enumerate(_unit_tags(product, count), start=1)
    ])
    reconcile_individual_product_from_assets(product)


def _to_individual(actor, product):
    count = product.total_quantity  # blockers leave only in-stock units, so every new unit is available
    product.tracking_mode = TrackingMode.INDIVIDUAL
    product.save(update_fields=["tracking_mode", "updated_at"])
    add_units(product, count)
    return {"units_created": count, "units_retired": 0}


def _to_quantity(actor, product):
    units = list(InventoryAsset.objects.select_for_update().filter(product_id=product.pk)
                 .exclude(status=InventoryAsset.Status.RETIRED).order_by("pk"))
    for unit in units:
        for qr in QrCode.objects.filter(makerspace_id=unit.makerspace_id, target_type=QrCode.TargetType.ASSET,
                                        target_id=unit.pk, status=QrCode.Status.ACTIVE):
            revoke_qr_code(actor, qr)
        unit.status = InventoryAsset.Status.RETIRED
        unit.save(update_fields=["status", "updated_at"])
    product.tracking_mode = TrackingMode.QUANTITY
    fields = ["tracking_mode", "updated_at"]
    if units:  # no units at all means the buckets are the only record (an old direct-PATCH item): keep them
        product.available_quantity = product.total_quantity = len(units)
        fields += ["available_quantity", "total_quantity"]
    save_stock_change(product, update_fields=fields)
    return {"units_created": 0, "units_retired": len(units)}


def convert_tracking_mode(actor, product, target):
    """Convert ``product`` to ``target``; raises :class:`TrackingConversionRefused` (409) when blocked."""
    if target not in TrackingMode.values:
        raise TrackingConversionRefused("invalid_target", gettext("Choose quantity or individual."))
    with transaction.atomic():
        space = require_module_locked(product.makerspace_id, "asset_units" if target == TrackingMode.INDIVIDUAL else "public_inventory")
        locked = InventoryProduct.objects.select_for_update().select_related("makerspace").get(pk=product.pk)
        locked.makerspace = space
        if locked.tracking_mode == target:
            raise TrackingConversionRefused("already_target_mode", gettext("This item is already tracked that way."))
        blockers = conversion_blockers(locked, target)
        if blockers:
            raise TrackingConversionRefused(
                "conversion_blocked",
                gettext("Resolve these first: {items}").format(items=" ".join(b["detail"] for b in blockers)),
                blockers,
            )
        before = {"tracking_mode": locked.tracking_mode, "total_quantity": locked.total_quantity}
        result = (_to_individual if target == TrackingMode.INDIVIDUAL else _to_quantity)(actor, locked)
        audit.record(actor, "inventory.tracking_converted", makerspace=locked.makerspace, target=locked,
                     meta={"from": before["tracking_mode"], "to": target, "total_quantity": before["total_quantity"],
                           "units_created": result["units_created"], "units_retired": result["units_retired"]})
    locked.refresh_from_db()
    return locked
