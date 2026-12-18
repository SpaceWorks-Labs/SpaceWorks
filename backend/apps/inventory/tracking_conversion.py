"""Explicit, audited quantity <-> individual conversion (decision 1091).

A tracking mode is never a side effect of a field PATCH or a QR assignment. This is the only place it
changes on an existing product, and it keeps the availability invariants:

* quantity -> individual creates exactly ``total_quantity`` units (all in stock, no QR yet) in one
  transaction, so units == total holds the moment the mode flips.
* individual -> quantity needs every unit on the shelf; the unit rows are retired (never deleted) and
  their active QR codes revoked, so loans, scans, evidence and audit stay readable.

The availability module rebuilds the stock buckets from the unit rows.
"""

from django.db import transaction
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.boxes.models import QrCode
from apps.boxes.services import revoke_qr_code
from apps.inventory.availability import (
    reconcile_individual_product_from_assets,
    restore_quantity_tracking,
)
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused, conversion_blockers
from apps.makerspaces import limits
from apps.makerspaces.authority_lock import require_under_lock
from apps.makerspaces.guards import require_module, require_module_locked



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


MAX_CONVERSION_UNITS = 500


def _to_individual(actor, product):
    count = product.total_quantity  # blockers leave only in-stock units, so every new unit is available
    if count > MAX_CONVERSION_UNITS:
        raise ValidationError({"detail": gettext("A conversion can create at most 500 units."), "code": "conversion_unit_limit"})
    product.tracking_mode = TrackingMode.INDIVIDUAL
    product.save(update_fields=["tracking_mode", "updated_at"])
    add_units(product, count)
    return {"units_created": count, "units_retired": 0}


def _to_quantity(actor, product, units, qrs):
    for qr in qrs:
        revoke_qr_code(actor, qr)
    for unit in units:
        unit.status = InventoryAsset.Status.RETIRED
        unit.save(update_fields=["status", "updated_at"])
    restore_quantity_tracking(product, len(units))
    return {"units_created": 0, "units_retired": len(units)}


def convert_tracking_mode(actor, product, target):
    """Convert ``product`` to ``target``; raises :class:`TrackingConversionRefused` (409) when blocked."""
    if target not in TrackingMode.values:
        raise TrackingConversionRefused("invalid_target", gettext("Choose quantity or individual."))
    with transaction.atomic():
        space = require_module_locked(product.makerspace_id, "asset_units" if target == TrackingMode.INDIVIDUAL else "public_inventory")
        require_module(space, "public_inventory")
        require_under_lock(actor, space.pk, lambda: rbac.can(
            User.objects.get(pk=actor.pk), rbac.Action.EDIT_INVENTORY, space.pk,
        ))
        if target == TrackingMode.QUANTITY:
            unit_rows = InventoryAsset.objects.filter(makerspace=space, product_id=product.pk).exclude(
                status=InventoryAsset.Status.RETIRED,
            )
            qrs = list(QrCode.objects.select_for_update().filter(
                makerspace=space, target_type=QrCode.TargetType.ASSET,
                target_id__in=unit_rows.values("pk"), status=QrCode.Status.ACTIVE,
            ).order_by("pk"))
            units = list(unit_rows.select_for_update().order_by("pk"))
        locked = InventoryProduct.objects.select_for_update().get(pk=product.pk, makerspace=space)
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
        result = (_to_individual(actor, locked) if target == TrackingMode.INDIVIDUAL
                  else _to_quantity(actor, locked, units, qrs))
        audit.record(actor, "inventory.tracking_converted", makerspace=locked.makerspace, target=locked,
                     meta={"from": before["tracking_mode"], "to": target, "total_quantity": before["total_quantity"],
                           "units_created": result["units_created"], "units_retired": result["units_retired"]})
    locked.refresh_from_db()
    return locked
