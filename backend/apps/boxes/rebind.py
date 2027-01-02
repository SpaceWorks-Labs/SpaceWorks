from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from apps.accounts import rbac
from apps.accounts.models import User
from apps.audit import services as audit
from apps.boxes.access import locked_qr_for_action, qr_for_action, rebind_targets, require_labelable_asset
from apps.boxes.exceptions import Conflict
from apps.boxes.asset_rebind import (
    _require_transfer_permission, asset_has_active_public_loan, asset_has_open_reviewed_request,
    move_asset_across_makerspaces,
)
from apps.boxes.models import QrCode, QrScanEvent
from apps.boxes.rebind_results import QrRebindResult
from apps.core.lock_order import makerspace_write_boundary
from apps.hardware_requests.self_checkout_workflow import qr_has_active_loan
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.makerspaces.guards import require_module
from apps.tenant_rls.context import bind, tenant_context


BUSY_UNIT_STATUSES = {InventoryAsset.Status.RESERVED, InventoryAsset.Status.ISSUED, InventoryAsset.Status.LOST}


def rebind_qr_target(user, qr_id, data):
    current = qr_for_action(user, rbac.Action.MANAGE_QR, pk=qr_id)
    asset_move = data.get("destination_makerspace_id") and current.target_type == QrCode.TargetType.ASSET
    if asset_move:
        target_space_id = data["destination_makerspace_id"]
    else:
        target_space_id = _target_space_id(user, current.makerspace_id, data)
        if target_space_id is None:
            raise NotFound()
    if asset_move or target_space_id != current.makerspace_id:
        _require_transfer_permission(user, current.makerspace_id, target_space_id)
    tenant_ids = {current.makerspace_id, target_space_id} - {None}
    with tenant_context(tenant_ids, label="qr.rebind"), makerspace_write_boundary(
        tenant_ids, role="write",
    ) as spaces:
        if not asset_move:
            require_module(spaces[current.makerspace_id], "qr_management")
        qr = locked_qr_for_action(
            user, rbac.Action.MANAGE_QR, pk=qr_id, makerspace_id=current.makerspace_id, target_type=current.target_type,
        )
        if qr.status != QrCode.Status.ACTIVE:
            raise ValidationError(gettext("QR code is not active."))
        require_module(qr.makerspace, "qr_management")
        if asset_move:
            return move_asset_across_makerspaces(
                user,
                qr,
                target_space_id,
                data.get("destination_product_id"),
                data.get("new_name", ""),
                request_target_id=data.get("target_id"),
            )
        if qr_has_active_loan(qr.makerspace, qr):
            raise Conflict(gettext("Cannot rebind a QR with an outstanding loan."))

        target_type = data["target_type"]
        target = get_object_or_404(rebind_targets(user, target_type).select_for_update(),
                                   pk=data["target_id"], makerspace_id=target_space_id)
        cross = target.makerspace_id != qr.makerspace_id
        _require_rebind_permission(user, qr, target, target_type, cross)
        _guard_rebind_targets(qr, target, target_type)
        if _target_has_qr(qr, target, target_type):
            raise Conflict(gettext("Target already has an active QR code."))

        old_meta = {
            "old_makerspace_id": qr.makerspace_id,
            "old_target_type": qr.target_type,
            "old_target_id": qr.target_id,
        }
        old_name = _target_name(target, target_type)
        qr.makerspace_id = target.makerspace_id
        qr.target_type = target_type
        qr.target_id = target.id
        try:
            with transaction.atomic():
                qr.save(update_fields=["makerspace", "target_type", "target_id", "updated_at"])
        except IntegrityError:
            raise Conflict(gettext("Target already has an active QR code."))

        new_name = data.get("new_name", "").strip()
        if new_name:
            _rename_target(user, target, target_type, old_name, new_name)
        QrScanEvent.objects.create(
            makerspace=qr.makerspace,
            qr_code=qr,
            actor=user,
            context=QrScanEvent.Context.REASSIGNMENT,
        )
        audit.record(
            user,
            "qr.rebound",
            makerspace=qr.makerspace,
            target=qr,
            meta={
                **old_meta,
                "new_makerspace_id": qr.makerspace_id,
                "new_target_type": target_type,
                "new_target_id": target.id,
                "new_name": new_name,
            },
        )
        return QrRebindResult(qr=qr)


def _target_space_id(user, source_id, data):
    def lookup():
        return rebind_targets(user, data["target_type"]).filter(pk=data["target_id"]).values_list(
            "makerspace_id", flat=True,
        ).first()

    target_space_id = lookup()
    if target_space_id is not None or not rbac.can(user, rbac.Action.TRANSFER_STOCK, source_id):
        return target_space_id
    allowed = rbac.makerspaces_for_action(user, rbac.Action.TRANSFER_STOCK)
    if allowed is rbac.ALL:
        # An all-space transfer actor may resolve this single RBAC-filtered target.
        with bind(None):
            return lookup()
    if allowed:
        with tenant_context(allowed, label="qr.rebind_destination"):
            return lookup()
    return None


def _guard_rebind_targets(qr, target, target_type):
    if qr.target_type == QrCode.TargetType.ASSET:
        source = InventoryAsset.objects.select_for_update().filter(
            pk=qr.target_id, makerspace_id=qr.makerspace_id,
        ).first()
        if source is not None:
            _guard_asset_rebindable(source)
    if target_type == QrCode.TargetType.ASSET:
        _guard_asset_rebindable(target)
        product = InventoryProduct.objects.select_for_update().get(pk=target.product_id, makerspace_id=target.makerspace_id)
    else:
        product = target
        if product.tracking_mode == TrackingMode.INDIVIDUAL:
            raise ValidationError(
                {"detail": gettext("Individual-tracked inventory requires unit QR codes.")},
                code="target_product_individual",
            )
    if product.is_archived:
        raise Conflict(gettext("Cannot rebind a QR to archived inventory."), code="target_product_archived")


def _guard_asset_rebindable(asset):
    require_labelable_asset(asset)
    if asset_has_open_reviewed_request(asset):
        raise Conflict(gettext("Cannot rebind a unit linked to an open reviewed request."), code="asset_on_reviewed_request")
    if asset_has_active_public_loan(asset):
        raise Conflict(gettext("Cannot rebind a unit with an outstanding loan."), code="asset_on_loan")
    if asset.status in BUSY_UNIT_STATUSES:
        raise Conflict(gettext("Cannot rebind a reserved, issued or lost unit."), code="asset_unavailable")


def _require_rebind_permission(user, qr, target, target_type, cross):
    if cross:
        _require_transfer_permission(user, qr.makerspace_id, target.makerspace_id)
        if qr.target_type != QrCode.TargetType.PRODUCT or target_type != QrCode.TargetType.PRODUCT:
            raise ValidationError(gettext("Only products can be rebound across makerspaces."))
        require_module(target.makerspace, "qr_management")
        return
    allowed = user.access_status == User.AccessStatus.ACTIVE and rbac.can(
        user, rbac.Action.MANAGE_QR, qr.makerspace_id,
    ) and rbac.can(
        user,
        rbac.Action.EDIT_INVENTORY,
        qr.makerspace_id,
    )
    if not allowed:
        raise PermissionDenied()


def _target_has_qr(qr, target, target_type):
    return (
        QrCode.objects
        .filter(
            makerspace_id=target.makerspace_id,
            target_type=target_type,
            target_id=target.id,
            status=QrCode.Status.ACTIVE,
        )
        .exclude(pk=qr.pk)
        .exists()
    )


def _target_name(target, target_type):
    if target_type == QrCode.TargetType.ASSET:
        return target.asset_tag
    return target.name


def _rename_target(user, target, target_type, old_name, new_name):
    if target_type == QrCode.TargetType.PRODUCT:
        target.name = new_name
        target.save(update_fields=["name", "updated_at"])
    else:
        target.asset_tag = new_name
        try:
            with transaction.atomic():
                target.save(update_fields=["asset_tag", "updated_at"])
        except IntegrityError as exc:
            raise ValidationError(gettext("An asset with that tag already exists.")) from exc
    audit.record(
        user,
        "inventory.renamed",
        makerspace=target.makerspace,
        target=target,
        meta={"old_name": old_name, "new_name": new_name},
    )
