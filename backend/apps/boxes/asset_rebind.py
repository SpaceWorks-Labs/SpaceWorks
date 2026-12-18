from django.utils.translation import gettext
from django.apps import apps
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.boxes.exceptions import Conflict
from apps.boxes.models import QrCode, QrScanEvent
from apps.boxes.rebind_results import QrRebindResult
from apps.hardware_requests.models import PublicToolLoan
from apps.hardware_requests.asset_link_models import HardwareRequestItemAsset
from apps.hardware_requests.self_checkout_workflow import qr_has_active_loan
from apps.inventory import availability
from apps.inventory.availability import InsufficientStock
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory.tracking_conversion_blockers import OPEN_REQUEST_STATUSES
from apps.makerspaces import limits
from apps.makerspaces.guards import require_module_locked


def move_asset_across_makerspaces(
    user, qr, dest_makerspace_id, destination_product_id, new_name, request_target_id=None
):
    if qr.target_type != QrCode.TargetType.ASSET:
        raise ValidationError(gettext("QR code does not target an asset."))
    if request_target_id is not None and int(request_target_id) != qr.target_id:
        raise ValidationError(gettext("target_id must match the scanned asset."))

    source_makerspace_id = qr.makerspace_id
    _require_transfer_permission(user, source_makerspace_id, dest_makerspace_id)
    if int(dest_makerspace_id) == source_makerspace_id:
        raise ValidationError(gettext("Destination makerspace must be different."))

    dest_makerspace = require_module_locked(dest_makerspace_id, "qr_management")
    asset = get_object_or_404(InventoryAsset.objects.select_for_update(), pk=qr.target_id, makerspace_id=source_makerspace_id)
    _guard_asset_is_movable(asset, qr)
    schedule_ids = []
    if apps.is_installed("apps.maintenance"):
        from apps.maintenance.asset_moves import prepare_asset_move
        schedule_ids = prepare_asset_move(asset)
    limits.check_quota(dest_makerspace, "assets", adding=1)

    source_product_id = asset.product_id
    candidate_ids = _destination_candidate_ids(
        asset.product.name,
        dest_makerspace.id,
        destination_product_id,
    )
    locked_products = {
        product.id: product
        for product in InventoryProduct.objects.select_for_update()
        .filter(Q(pk=source_product_id, makerspace_id=source_makerspace_id)
                | Q(pk__in=candidate_ids, makerspace_id=dest_makerspace.id))
        .order_by("pk")
    }
    source_product = locked_products.get(source_product_id)
    if source_product is None:
        raise Http404
    dest_product = _resolve_destination_product(
        locked_products,
        dest_makerspace,
        source_product,
        candidate_ids,
        destination_product_id,
    )
    old_tag = asset.asset_tag
    final_tag = (new_name or "").strip() or old_tag
    if (
        InventoryAsset.objects.filter(makerspace_id=dest_makerspace.id, asset_tag=final_tag)
        .exclude(pk=asset.pk)
        .exists()
    ):
        raise Conflict(gettext("An asset with that tag already exists in the destination makerspace."))

    asset.product = dest_product
    asset.makerspace = dest_makerspace
    asset.box = None
    asset.public_self_checkout_enabled = False
    asset.asset_tag = final_tag
    try:
        with transaction.atomic():
            asset.save(update_fields=[
                "product", "makerspace", "box", "public_self_checkout_enabled",
                "asset_tag", "updated_at",
            ])
    except IntegrityError as exc:
        raise Conflict(gettext("An asset with that tag already exists in the destination makerspace.")) from exc

    qr.makerspace = dest_makerspace
    try:
        with transaction.atomic():
            qr.save(update_fields=["makerspace", "updated_at"])
    except IntegrityError as exc:
        raise Conflict(gettext("Target already has an active QR code.")) from exc

    try:
        availability.adjust_quantities(
            source_product,
            delta_available=-1,
            delta_damaged=0,
            delta_lost=0,
            reason="Cross-makerspace asset move (out)",
            actor=user,
        )
        availability.adjust_quantities(
            dest_product,
            delta_available=1,
            delta_damaged=0,
            delta_lost=0,
            reason="Cross-makerspace asset move (in)",
            actor=user,
        )
    except InsufficientStock as exc:
        raise Conflict(str(exc)) from exc

    warranty_id = _move_asset_warranty(asset, source_makerspace_id)
    QrScanEvent.objects.create(
        makerspace=dest_makerspace,
        qr_code=qr,
        actor=user,
        context=QrScanEvent.Context.REASSIGNMENT,
    )
    audit.record(
        user,
        "inventory.asset_moved_makerspace",
        makerspace=dest_makerspace,
        target=asset,
        meta={
            "old_makerspace_id": source_makerspace_id,
            "new_makerspace_id": dest_makerspace.id,
            "asset_id": asset.id,
            "dest_product_id": dest_product.id,
            "old_tag": old_tag,
            "new_tag": final_tag,
            **({"deactivated_maintenance_schedule_ids": schedule_ids} if schedule_ids else {}),
            **({"warranty_id": warranty_id} if warranty_id is not None else {}),
        },
    )
    return QrRebindResult(qr=qr)


def _move_asset_warranty(asset, source_makerspace_id):
    if not apps.is_installed("apps.warranty"):
        return None
    Warranty = apps.get_model("warranty", "Warranty")
    warranty = Warranty.objects.select_for_update().filter(asset=asset, makerspace_id=source_makerspace_id).first()
    if warranty is None:
        return None
    # Document ownership is through the warranty. Their stored keys remain valid:
    # only new uploads are validated against the current makerspace's prefix.
    warranty.makerspace_id = asset.makerspace_id
    warranty.vendor_id = None
    warranty.save(update_fields=["makerspace", "vendor", "updated_at"])
    return warranty.pk


def _require_transfer_permission(user, source_makerspace_id, dest_makerspace_id):
    if user.access_status != User.AccessStatus.ACTIVE:
        raise PermissionDenied()
    if not (
        rbac.can(user, rbac.Action.TRANSFER_STOCK, source_makerspace_id)
        and rbac.can(user, rbac.Action.TRANSFER_STOCK, dest_makerspace_id)
    ):
        raise PermissionDenied()


def _guard_asset_is_movable(asset, qr):
    if asset.status != InventoryAsset.Status.AVAILABLE:
        raise Conflict(gettext("asset is not available to move"))
    if qr_has_active_loan(qr.makerspace, qr):
        raise Conflict(gettext("Cannot move an asset with an outstanding loan."))
    if asset_has_open_reviewed_request(asset):
        raise Conflict(gettext("Cannot move an asset linked to an outstanding request."))
    if asset_has_active_public_loan(asset):
        raise Conflict(gettext("Cannot move an asset with an outstanding loan."))


def asset_has_open_reviewed_request(asset):
    return HardwareRequestItemAsset.objects.filter(
        asset=asset,
        outcome=HardwareRequestItemAsset.Outcome.ISSUED,
        request_item__request__makerspace_id=asset.makerspace_id,
        request_item__request__status__in=OPEN_REQUEST_STATUSES,
    ).exists()


def asset_has_active_public_loan(asset):
    return PublicToolLoan.objects.filter(
        makerspace_id=asset.makerspace_id,
        status=PublicToolLoan.Status.CHECKED_OUT,
    ).filter(
        Q(asset_ids__contains=[asset.id]) | Q(target_type=QrCode.TargetType.ASSET, target_id=asset.id),
    ).exists()


def _destination_candidate_ids(product_name, dest_makerspace_id, destination_product_id):
    if destination_product_id is not None:
        return {int(destination_product_id)}
    return set(
        InventoryProduct.objects.filter(
            makerspace_id=dest_makerspace_id,
            is_archived=False,
            name__iexact=product_name,
        ).values_list("id", flat=True)
    )


def _resolve_destination_product(
    locked_products, dest_makerspace, source_product, candidate_ids, destination_product_id
):
    if destination_product_id is not None:
        product = locked_products.get(int(destination_product_id))
        if (
            product is None
            or product.makerspace_id != dest_makerspace.id
            or product.tracking_mode != TrackingMode.INDIVIDUAL
            or product.is_archived
        ):
            raise ValidationError(gettext("destination_product_id must be an unarchived individual product in the destination makerspace."))
        return product

    candidates = [locked_products[pk] for pk in sorted(candidate_ids) if pk in locked_products]
    if any(product.tracking_mode == TrackingMode.QUANTITY for product in candidates):
        raise Conflict(gettext("destination has a quantity-tracked product with this name"))
    individual = next(
        (product for product in candidates if product.tracking_mode == TrackingMode.INDIVIDUAL),
        None,
    )
    if individual is not None:
        return individual
    limits.check_quota(dest_makerspace, "products", adding=1)
    return InventoryProduct.objects.create(
        makerspace=dest_makerspace,
        name=source_product.name,
        tracking_mode=TrackingMode.INDIVIDUAL,
        is_public=False,
        total_quantity=0,
        available_quantity=0,
        box=None,
    )
