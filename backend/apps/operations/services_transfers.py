from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts import rbac
from apps.audit import services as audit
from apps.boxes.models import Box
from apps.inventory import availability
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.operations.exceptions import OperationsInvalidTransition
from apps.operations.models import InventoryAdjustment, StockTransfer, StockTransferLine
from apps.operations.services_shared import _container
from apps.operations.services_transfer_splits import move_quantity_stock


def apply_stock_transfer(actor, makerspace, data):
    with transaction.atomic():
        destination_makerspace_id = data.get("destination_makerspace_id") or makerspace.id
        # Fence both tenants before any product locks; opposite-direction moves
        # acquire the same ordered locks and serialize with API product creators.
        action = (rbac.Action.TRANSFER_STOCK if destination_makerspace_id != makerspace.pk
                  else rbac.Action.EDIT_INVENTORY)
        spaces = list(rbac.scope_by_action(actor, action, Makerspace.objects.all(), field="id").select_for_update().filter(
            pk__in={makerspace.pk, destination_makerspace_id},
        ).order_by("pk"))
        locked_spaces = {space.pk: space for space in spaces}
        if {makerspace.pk, destination_makerspace_id} - locked_spaces.keys():
            raise NotFound()
        makerspace = locked_spaces[makerspace.pk]
        # Both endpoints are locked: no credit into a disabled destination module.
        for space in spaces:
            require_module(space, "stock_transfers")
        from apps.managed_hosting.extra_quotas import check_extra_quota_locked
        check_extra_quota_locked(makerspace, "stock_transfers_monthly")  # decision 328a: refuses only a NEW transfer
        is_cross = destination_makerspace_id != makerspace.id
        source = _transfer_container(data.get("source_container_id"), makerspace.id, "source_container_id")
        # For a cross-makerspace move the destination container lives in the
        # destination makerspace; intra-makerspace keeps it in the same one.
        destination = _transfer_container(
            data.get("destination_container_id"),
            destination_makerspace_id if is_cross else makerspace.id,
            "destination_container_id",
        )
        transfer = StockTransfer.objects.create(
            makerspace=makerspace,
            source_container=source,
            destination_container=destination,
            source_makerspace=makerspace,
            destination_makerspace_id=destination_makerspace_id,
            created_by=actor,
            reason=data["reason"],
            applied_at=timezone.now(),
        )
        for line_data in data["lines"]:
            if is_cross:
                _apply_cross_makerspace_line(
                    actor, transfer, makerspace, destination_makerspace_id, destination, line_data
                )
            else:
                _apply_intra_makerspace_line(
                    actor, transfer, makerspace, source, destination, line_data
                )
        audit.record(actor, "stock_transfer.applied", makerspace=makerspace, target=transfer)
        if is_cross:
            destination_makerspace = Makerspace.objects.get(pk=destination_makerspace_id)
            audit.record(
                actor,
                "stock_transfer.received",
                makerspace=destination_makerspace,
                target=transfer,
                meta={"source_makerspace_id": makerspace.id},
            )
        return transfer


def _transfer_container(container_id, makerspace_id, field):
    try:
        return _container(container_id, makerspace_id)
    except Box.DoesNotExist:
        raise ValidationError({field: gettext("Select a container in the right makerspace.")}) from None


def _line_target(queryset, field, pk, makerspace):
    """The line's product/asset in THIS makerspace, or a typed 400 (never a 500 for a foreign or unknown id)."""
    try:
        return queryset.get(pk=pk, makerspace=makerspace)
    except queryset.model.DoesNotExist:
        raise ValidationError({field: gettext("Select an item in this makerspace.")}) from None


_LOAN_OWNED = (InventoryAsset.Status.ISSUED, InventoryAsset.Status.RESERVED)


def _refuse_loan_owned_status(asset, to_status):
    """A transfer relocates stock; leaving or entering issued/reserved belongs to the loan workflows (evidence, scans,
    request state), so a transfer line may not do it."""
    if InventoryAsset.Status.RETIRED in (asset.status, to_status):
        return  # no bucket backs retired: the availability module refuses it with its own 400
    if asset.status in _LOAN_OWNED or to_status in _LOAN_OWNED:
        raise OperationsInvalidTransition({
            "code": "asset_status_owned_by_loans",
            "detail": gettext("An issued or reserved unit changes status through its loan, not through a transfer."),
        })


def _apply_intra_makerspace_line(actor, transfer, makerspace, source, destination, line_data):
    """Relocate a product/asset between containers within one makerspace."""
    product = None
    asset = None
    split_created = False
    quantity = line_data.get("quantity") or 1
    if line_data.get("asset_id"):
        asset = _line_target(
            InventoryAsset.objects.select_for_update().select_related("product"),
            "asset_id", line_data["asset_id"], makerspace,
        )
        if source and asset.box_id != source.id:
            raise ValidationError({"asset_id": gettext("Asset is not in the source container.")})
        from_status = line_data.get("from_status") or ""
        if from_status and asset.status != from_status:
            raise ValidationError({"from_status": gettext("Asset is not currently in this status.")})
        to_status = line_data.get("to_status") or ""
        if to_status and to_status != asset.status:
            _refuse_loan_owned_status(asset, to_status)
            try:
                availability.move_asset_status(asset, to_status)
            except availability.InsufficientStock as exc:
                raise ValidationError({"to_status": str(exc)}) from exc
        asset.box = destination
        asset.save(update_fields=["box", "updated_at"])
        product = asset.product
    else:
        product = _line_target(
            InventoryProduct.objects.select_for_update(), "product_id", line_data["product_id"], makerspace,
        )
        if source and product.box_id != source.id:
            raise ValidationError({"product_id": gettext("Product is not in the source container.")})
        destination_product, split_created = move_quantity_stock(
            product,
            destination,
            quantity,
        )
    StockTransferLine.objects.create(
        transfer=transfer,
        product=None if asset else product,
        asset=asset,
        quantity=quantity,
        from_status=line_data.get("from_status", ""),
        to_status=line_data.get("to_status", ""),
        notes=line_data.get("notes", ""),
    )
    adjustment_product = product
    if not asset and split_created:
        adjustment_product = destination_product
    InventoryAdjustment.objects.create(
        makerspace=makerspace,
        transfer=transfer,
        product=None if asset else adjustment_product,
        asset=asset,
        reason=transfer.reason,
        created_by=actor,
    )


def _apply_cross_makerspace_line(
    actor, transfer, source_makerspace, dest_makerspace_id, dest_container, line_data
):
    """Actually move available quantity stock from one makerspace to another.

    Quantity is decremented on the source product and credited to a find-or-create
    product (matched by name) in the destination makerspace. Individual-tracked
    products / explicit asset lines are rejected: relocating serialized units also
    means re-scoping their asset rows + QR codes across tenants, which is out of
    scope here — move quantity stock instead."""
    if line_data.get("asset_id"):
        raise ValidationError(
            {"asset_id": gettext("Individual asset units cannot be moved across makerspaces; transfer quantity stock instead.")}
        )
    quantity = line_data.get("quantity") or 1
    src = _line_target(
        InventoryProduct.objects.select_for_update(), "product_id", line_data["product_id"], source_makerspace,
    )
    if src.tracking_mode == TrackingMode.INDIVIDUAL:
        raise ValidationError(
            {"product_id": gettext("Individual-tracked products cannot be moved across makerspaces yet.")}
        )
    if quantity > src.available_quantity:
        raise ValidationError({"quantity": gettext("Cannot transfer more than the available stock.")})

    dest_queryset = InventoryProduct.objects.select_for_update().filter(
        makerspace_id=dest_makerspace_id,
        name__iexact=src.name,
        category_id=src.category_id,
        box=dest_container,
        is_archived=False,
    )
    dest = dest_queryset.first()
    if dest is not None and dest.tracking_mode == TrackingMode.INDIVIDUAL:
        # Crediting quantity onto an individual-tracked product would create phantom
        # units with no backing InventoryAsset/QR rows. Refuse instead of corrupting.
        raise ValidationError(
            {"product_id": gettext("Destination already has an individual-tracked product with this name.")}
        )
    if dest is None:
        destination_space = Makerspace.objects.get(pk=dest_makerspace_id)
        limits.check_quota(destination_space, "products", adding=1)
        dest = InventoryProduct.objects.create(
            makerspace_id=dest_makerspace_id,
            name=src.name,
            description=src.description,
            tracking_mode=TrackingMode.QUANTITY,
            box=dest_container,
            total_quantity=0,
            available_quantity=0,
            # Don't auto-publish into the destination's public catalog; the
            # receiving makerspace opts in explicitly.
            is_public=False,
        )
    availability.transfer_available_quantity(src, dest, quantity)

    StockTransferLine.objects.create(
        transfer=transfer,
        product=src,
        asset=None,
        quantity=quantity,
        from_status=line_data.get("from_status", ""),
        to_status=line_data.get("to_status", ""),
        notes=line_data.get("notes", "") or f"Moved to makerspace #{dest_makerspace_id} product #{dest.id}",
    )
    InventoryAdjustment.objects.create(
        makerspace=source_makerspace,
        transfer=transfer,
        product=src,
        delta_available=-quantity,
        reason=transfer.reason,
        created_by=actor,
    )
    InventoryAdjustment.objects.create(
        makerspace_id=dest_makerspace_id,
        transfer=transfer,
        product=dest,
        delta_available=quantity,
        reason=transfer.reason,
        created_by=actor,
    )
