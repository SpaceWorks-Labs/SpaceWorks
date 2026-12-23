from django.utils.translation import gettext
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.lock_order import lock_makerspace_rows
from apps.accounts import rbac
from apps.audit import services as audit
from apps.boxes.models import Box
from apps.inventory import availability
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import Category, InventoryAsset, InventoryProduct, TrackingMode
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.operations.exceptions import OperationsInvalidTransition
from apps.operations.models import InventoryAdjustment, StockTransfer, StockTransferLine
from apps.operations.services_shared import _container
from apps.operations.services_transfer_replay import transfer_fingerprints
from apps.operations.services_transfer_splits import move_quantity_stock
from apps.tenant_rls.context import tenant_context


def apply_stock_transfer(actor, makerspace, data):
    destination_makerspace_id = data.get("destination_makerspace_id") or makerspace.id
    tenant_ids = {makerspace.pk, destination_makerspace_id}
    action = (rbac.Action.TRANSFER_STOCK if destination_makerspace_id != makerspace.pk
              else rbac.Action.EDIT_INVENTORY)
    # The request is bound to the source space only. Widen it to exactly these two spaces, and
    # only for an actor who may act in both, or row-level security refuses the credit side.
    if not all(rbac.can(actor, action, tenant_id) for tenant_id in tenant_ids):
        raise NotFound()
    with tenant_context(tenant_ids, label="stock.transfer"), transaction.atomic():
        # Fence both tenants before any product locks; opposite-direction moves
        # acquire the same ordered locks and serialize with API product creators.
        scoped_spaces = rbac.scope_by_action(actor, action, Makerspace.objects.all(), field="id")
        spaces = list(lock_makerspace_rows((makerspace.pk, destination_makerspace_id), role="write", rows=scoped_spaces))
        locked_spaces = {space.pk: space for space in spaces}
        if {makerspace.pk, destination_makerspace_id} - locked_spaces.keys():
            raise NotFound()
        makerspace = locked_spaces[makerspace.pk]
        # Both endpoints are locked: no credit into a disabled destination module.
        for space in spaces:
            require_module(space, "stock_transfers")
        key_hash, request_hash = transfer_fingerprints(actor, data, destination_makerspace_id)
        if key_hash:
            previous = StockTransfer.objects.filter(makerspace=makerspace, idempotency_key_hash=key_hash).first()
            if previous is not None:
                if previous.request_fingerprint != request_hash:
                    raise OperationsInvalidTransition(
                        gettext("This idempotency key was already used with a different payload."),
                        code="idempotency_key_reused",
                    )
                return previous
        from apps.managed_hosting.extra_quotas import check_extra_quota_locked
        check_extra_quota_locked(makerspace, "stock_transfers_monthly")  # decision 328a: refuses only a NEW transfer
        is_cross = destination_makerspace_id != makerspace.id
        source = _transfer_container(data.get("source_container_id"), makerspace.id, "source_container_id")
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
            idempotency_key_hash=key_hash,
            request_fingerprint=request_hash,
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


def _transfer_quantity(line_data):
    quantity = line_data.get("quantity", 1)
    if not 1 <= quantity <= MAX_STOCK_QUANTITY:
        raise ValidationError({"detail": gettext("Transfer quantity is out of range."), "code": "quantity_out_of_range"})
    return quantity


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


def _require_asset_transferable(asset):
    from apps.boxes.asset_rebind import asset_has_active_public_loan, asset_has_open_reviewed_request

    if asset.status in _LOAN_OWNED or asset_has_active_public_loan(asset) or asset_has_open_reviewed_request(asset):
        raise ValidationError({
            "code": "asset_on_loan",
            "detail": gettext("An issued, reserved, or loaned unit cannot be transferred."),
        })


def _apply_intra_makerspace_line(actor, transfer, makerspace, source, destination, line_data):
    """Relocate a product/asset between containers within one makerspace."""
    product = None
    asset = None
    split_created = False
    quantity = _transfer_quantity(line_data)
    if line_data.get("asset_id"):
        if quantity != 1:  # a unit line moves exactly one unit, and the movement report sums this column
            raise ValidationError({"detail": gettext("Transfer quantity is out of range."),
                                   "code": "quantity_out_of_range"})
        asset = _line_target(
            InventoryAsset.objects.select_for_update().select_related("product"),
            "asset_id", line_data["asset_id"], makerspace,
        )
        _require_asset_transferable(asset)
        if source and asset.box_id != source.id:
            raise ValidationError({"asset_id": gettext("Asset is not in the source container.")})
        from_status = line_data.get("from_status") or ""
        if from_status and asset.status != from_status:
            raise ValidationError({"from_status": gettext("Asset is not currently in this status.")})
        to_status = line_data.get("to_status") or ""
        if asset.box_id == transfer.destination_container_id and (not to_status or to_status == asset.status):
            raise ValidationError({"destination_container_id": gettext("Asset is already in the destination container.")})
        if to_status and to_status != asset.status:
            if to_status in _LOAN_OWNED and asset.status != InventoryAsset.Status.RETIRED:
                raise OperationsInvalidTransition(
                    gettext("Assign issued or reserved status through the loan workflow."),
                    code="asset_status_owned_by_loans",
                )
            if to_status == InventoryAsset.Status.LOST and asset.status != InventoryAsset.Status.RETIRED:
                raise ValidationError({
                    "code": "invalid_transfer_status",
                    "detail": gettext("Report a unit as lost through the inventory loss workflow."),
                })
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
        if product.box_id == transfer.destination_container_id:
            raise ValidationError({"destination_container_id": gettext("Product is already in the destination container.")})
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
    adjustment_product = destination_product if split_created else product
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
    """Credit available stock to a quantity item in the destination makerspace."""
    if line_data.get("asset_id"):
        raise ValidationError(
            {"asset_id": gettext("Individual asset units cannot be moved across makerspaces; transfer quantity stock instead.")}
        )
    quantity = _transfer_quantity(line_data)
    src = _line_target(
        InventoryProduct.objects.select_for_update(), "product_id", line_data["product_id"], source_makerspace,
    )
    if transfer.source_container_id and src.box_id != transfer.source_container_id:
        raise ValidationError({"product_id": gettext("Product is not in the source container.")})
    if src.tracking_mode == TrackingMode.INDIVIDUAL:
        raise ValidationError(
            {"product_id": gettext("Individual-tracked products cannot be moved across makerspaces yet.")}
        )
    if quantity > src.available_quantity:
        raise ValidationError({"quantity": gettext("Cannot transfer more than the available stock.")})

    category = _destination_category(src.category, dest_makerspace_id)
    dest_queryset = InventoryProduct.objects.select_for_update().filter(
        makerspace_id=dest_makerspace_id,
        name__iexact=src.name,
        category=category,
        box=dest_container,
        is_archived=False,
    )
    dest = dest_queryset.first()
    if dest is not None and dest.tracking_mode == TrackingMode.INDIVIDUAL:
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
            category=category,
            box=dest_container,
            total_quantity=0,
            available_quantity=0,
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


def _destination_category(source_category, dest_makerspace_id):
    if source_category is None:
        return None
    categories = Category.objects.filter(makerspace_id=dest_makerspace_id).order_by("pk")
    return (categories.filter(slug=source_category.slug).first()
            or categories.filter(name__iexact=source_category.name).first())
