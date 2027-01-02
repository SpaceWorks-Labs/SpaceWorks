from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.core.exceptions import ObjectDoesNotExist
from apps.accounts import rbac
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit import services as audit
from apps.inventory.availability_types import MAX_STOCK_QUANTITY
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
from apps.makerspaces.guards import require_module_locked
from apps.notifications.emit import emit_notification
from apps.operations.models import (
    StocktakeLine,
    StocktakeSession,
)
from apps.boxes.models import Box
from apps.operations.services_stocktake_helpers import (
    StocktakeLineSkipped,
    _apply_ledger_entries,
    _asset_count,
    _counted_twice,
    _ledger_entries_for_line,
    _product_expected,
    _record_adjustment,
    _refuse_counted_twice,
    _refuse_product_count_on_individual,
    _refuse_scanned_unit_as_lost,
    _reject_duplicate_line,
    _validate_asset_count,
    _validate_item_container,
    _validate_line_container,
    _validate_line_fresh,
    _validate_line_scope,
)


from .exceptions import OperationsInvalidTransition
from .stocktake_discipline import session_policy, needs_approval


def _count_target(model, actor, pk, makerspace, action=rbac.Action.EDIT_INVENTORY):
    rows = rbac.scope_by_action(actor, action, model.objects.all())
    try:
        return rows.get(pk=pk, makerspace=makerspace)
    except ObjectDoesNotExist as exc:
        raise ValidationError(gettext("Select a count target in this makerspace.")) from exc


def _container(actor, pk, makerspace):
    return _count_target(Box, actor, pk, makerspace) if pk else None


def _locked_stocktake(actor, stocktake):
    space = require_module_locked(stocktake.makerspace_id, "stocktake")
    return rbac.scope_by_action(actor, rbac.Action.EDIT_INVENTORY,
                               StocktakeSession.objects.select_for_update()).get(pk=stocktake.pk, makerspace=space)


@transaction.atomic
def create_stocktake(actor, makerspace, data):
    makerspace = require_module_locked(makerspace, "stocktake")
    from apps.managed_hosting.extra_quotas import check_extra_quota
    check_extra_quota(makerspace, "stocktake_sessions_monthly")  # decision 328a: refuses only a NEW session
    try:
        container = _container(actor, data.get("container_id"), makerspace)
    except ObjectDoesNotExist as exc:
        raise ValidationError({"container_id": gettext("Select a container in this makerspace.")}) from exc
    stocktake = StocktakeSession.objects.create(
        makerspace=makerspace,
        container=container,
        started_by=actor,
        notes=data.get("notes", ""),
        **session_policy(makerspace, data, actor=actor),
    )
    audit.record(actor, "stocktake.created", makerspace=makerspace, target=stocktake)
    return stocktake


def resolve_scan_target(actor, stocktake, payload):
    from apps.accounts import rbac
    from apps.boxes.access import scanned_qr_for_action
    from apps.boxes.models import Box, QrCode

    # Pinned to the stocktake's space: an external label value is unique only there.
    qr = scanned_qr_for_action(actor, rbac.Action.VIEW_INVENTORY, payload, makerspace_id=stocktake.makerspace_id)
    if qr.makerspace_id != stocktake.makerspace_id:
        raise ValidationError(gettext("QR belongs to a different makerspace."))
    if qr.target_type == QrCode.TargetType.BOX:
        box = _count_target(Box, actor, qr.target_id, stocktake.makerspace, rbac.Action.VIEW_INVENTORY)
        return {"type": "box", "container_id": box.id, "label": box.label, "code": box.code}
    if qr.target_type == QrCode.TargetType.ASSET:
        asset = _count_target(InventoryAsset, actor, qr.target_id, stocktake.makerspace, rbac.Action.VIEW_INVENTORY)
        return {
            "type": "asset",
            "asset_id": asset.id,
            "product_id": asset.product_id,
            "asset_tag": asset.asset_tag,
            "product": asset.product.name,
            **({} if stocktake.blind else {"status": asset.status}),
        }
    product = _count_target(InventoryProduct, actor, qr.target_id, stocktake.makerspace, rbac.Action.VIEW_INVENTORY)
    return {"type": "product", "product_id": product.id, "name": product.name}


def add_stocktake_line(actor, stocktake, data):
    with transaction.atomic():
        locked = _locked_stocktake(actor, stocktake)
        if locked.status not in {StocktakeSession.Status.DRAFT, StocktakeSession.Status.COUNTING}:
            raise OperationsInvalidTransition(gettext("Cannot add count lines after stocktake is completed."))
        counted = data["counted_quantity"]
        if not 0 <= counted <= MAX_STOCK_QUANTITY:
            raise ValidationError({"detail": gettext("Stocktake count is out of range."), "code": "quantity_out_of_range"})
        product = None
        asset = None
        expected = 0
        condition = data.get("condition") or StocktakeLine.Condition.AVAILABLE
        try:
            container = _container(actor, data.get("container_id"), locked.makerspace)
        except ObjectDoesNotExist as exc:
            raise ValidationError({"container_id": gettext("Select a container in this makerspace.")}) from exc
        _validate_line_container(locked, container)
        if data.get("asset_id"):
            asset = _count_target(InventoryAsset, actor, data["asset_id"], locked.makerspace)
            _validate_asset_count(asset, data["counted_quantity"])
            if data.get("scanned"):
                _refuse_scanned_unit_as_lost(StocktakeLine(counted_quantity=counted, condition=condition))
            _validate_item_container(locked, container, asset=asset)
            condition, expected = _asset_count(asset, counted, condition)
        else:
            product = _count_target(InventoryProduct, actor, data["product_id"], locked.makerspace)
            _refuse_product_count_on_individual(product)
            _validate_item_container(locked, container, product=product)
            expected = _product_expected(product, condition)
        _reject_duplicate_line(actor, locked, product, asset, condition)
        try:
            line = StocktakeLine.objects.create(
                stocktake=locked,
                product=product,
                asset=asset,
                container=container,
                expected_quantity=expected,
                counted_quantity=counted,
                variance_quantity=counted - expected,
                condition=condition,
                notes=data.get("notes", ""),
            )
        except IntegrityError as exc:
            raise ValidationError(gettext("Duplicate stocktake line.")) from exc
        audit.record(actor, "stocktake.line_counted", makerspace=locked.makerspace, target=locked, meta={"line_id": line.id})
        return line


def complete_stocktake(actor, stocktake):
    with transaction.atomic():
        locked = _locked_stocktake(actor, stocktake)
        if locked.status != StocktakeSession.Status.COUNTING:
            raise OperationsInvalidTransition(gettext("Only counting stocktakes can be completed."))
        if locked.variance_threshold is not None and not locked.lines.exists():
            raise ValidationError(gettext("Count at least one line before completing a disciplined stocktake."))
        locked.approval_required = needs_approval(locked)
        locked.status = StocktakeSession.Status.COMPLETED if locked.approval_required else StocktakeSession.Status.APPROVED
        locked.completed_at = timezone.now()
        locked.save(update_fields=["status", "completed_at", "approval_required"])
        audit.record(actor, "stocktake.completed", makerspace=locked.makerspace, target=locked)
        from .notifications_p2_alerts import notify_stocktake, stocktake_intent
        notify_stocktake(locked, "completed")
        emit_notification(
            locked.makerspace,
            level="info",
            event="stocktake.completed",
            source_intent=stocktake_intent(locked, "completed"),
            title=gettext("Stocktake awaiting approval") if locked.approval_required else gettext("Stocktake ready to apply"),
            body=gettext('Stocktake #{pk} was completed. ').format(pk=locked.pk) + (
                gettext("Review is required.") if locked.approval_required else gettext("Variances are within the configured threshold.")),
        )
        return locked


def approve_stocktake(actor, stocktake):
    with transaction.atomic():
        locked = _locked_stocktake(actor, stocktake)
        if locked.status != StocktakeSession.Status.COMPLETED:
            raise OperationsInvalidTransition(gettext("Only completed stocktakes can be approved."))
        if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, locked.makerspace_id):
            raise PermissionDenied()
        from .stocktake_discipline import independent_approval_rows
        if not independent_approval_rows(StocktakeSession.objects.filter(pk=locked.pk), actor).exists():
            raise ValidationError(gettext("A different approver must review a variance above the threshold."))
        locked.status = StocktakeSession.Status.APPROVED
        locked.approved_by = actor
        locked.approved_at = timezone.now()
        locked.save(update_fields=["status", "approved_by", "approved_at"])
        audit.record(actor, "stocktake.approved", makerspace=locked.makerspace, target=locked)
        return locked


def apply_stocktake_adjustments(actor, stocktake):
    with transaction.atomic():
        locked = _locked_stocktake(actor, stocktake)
        if locked.status != StocktakeSession.Status.APPROVED:
            raise OperationsInvalidTransition(gettext("Only approved stocktakes can be applied."))
        if locked.approval_required and not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, locked.makerspace_id):
            raise PermissionDenied()
        skipped_lines = []
        lines = list(locked.lines.select_related("container").order_by("pk"))
        twice = _counted_twice(lines)
        for line in lines:
            try:
                with transaction.atomic():
                    if line.asset_id:
                        line.asset = InventoryAsset.objects.select_for_update().filter(
                            pk=line.asset_id, makerspace_id=locked.makerspace_id,
                        ).first()
                        if line.asset is None:
                            raise ValidationError(gettext("Stocktake line asset belongs to another makerspace."))
                    if line.product_id:
                        line.product = InventoryProduct.objects.select_for_update().filter(
                            pk=line.product_id, makerspace_id=locked.makerspace_id,
                        ).first()
                        if line.product is None:
                            raise ValidationError(gettext("Stocktake line product belongs to another makerspace."))
                    _refuse_counted_twice(line, twice)
                    try:
                        _validate_line_scope(locked, line)
                        _validate_line_fresh(line)
                        entries = _ledger_entries_for_line(actor, locked, line)
                    except (ValidationError, TrackingConversionRefused) as exc:
                        reason = exc.detail.get("detail") if isinstance(exc.detail, dict) else exc.detail[0]
                        raise StocktakeLineSkipped("line_invalid", str(reason or exc)) from exc
                    _apply_ledger_entries(entries)
                    _record_adjustment(actor, locked, line, entries)
            except StocktakeLineSkipped as exc:
                skipped_lines.append({"line_id": line.pk, "code": exc.code, "reason": str(exc)})
        locked.status = StocktakeSession.Status.APPLIED
        locked.save(update_fields=["status"])
        audit.record(
            actor, "stocktake.adjustments_applied", makerspace=locked.makerspace, target=locked,
            meta={"skipped_lines": skipped_lines} if skipped_lines else None,
        )
        locked.skipped_lines = skipped_lines
        return locked
