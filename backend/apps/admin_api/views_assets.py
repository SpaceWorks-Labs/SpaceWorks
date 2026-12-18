from django.utils.translation import gettext
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_related_makerspaces
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.admin_api.serializers_inventory import (
    InventoryAssetAdminSerializer,
    InventoryAssetAdminUpdateSerializer,
    InventoryAssetStatusActionSerializer,
)
from apps.admin_api.views_inventory import InventoryPagination
from apps.audit import services as audit
from apps.boxes.asset_rebind import asset_has_active_public_loan, asset_has_open_reviewed_request
from apps.boxes.exceptions import Conflict
from apps.boxes.models import QrCode
from apps.boxes.services import revoke_qr_code
from apps.hardware_requests.self_checkout_workflow import qr_has_active_loan
from apps.inventory import availability
from apps.openapi_errors import errors
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory.tracking_conversion_blockers import TrackingConversionRefused
from apps.makerspaces.guards import require_module, require_module_locked


class InventoryAssetListView(generics.ListAPIView):
    serializer_class = InventoryAssetAdminSerializer
    permission_classes = [IsActiveStaff]
    pagination_class = InventoryPagination

    @extend_schema(
        tags=["Admin inventory"],
        summary="List individual assets for an inventory product",
        parameters=[OpenApiParameter("q", str, required=False,
                                     description="Asset tag or serial number contains this text (UX-PRO-FIX-2 R3)."),
                    OpenApiParameter("page_size", int, required=False, description="Rows per page (at most 1000).")],
        responses={200: InventoryAssetAdminSerializer(many=True), **errors(401, 403, 404)},
    )
    def get(self, request, product_pk, *args, **kwargs):
        return super().get(request, product_pk, *args, **kwargs)

    def paginate_queryset(self, queryset):
        page = super().paginate_queryset(queryset)
        if page:
            active = {}
            for qr in QrCode.objects.filter(
                makerspace_id=page[0].makerspace_id, target_type=QrCode.TargetType.ASSET,
                target_id__in=[asset.pk for asset in page], status=QrCode.Status.ACTIVE,
            ).order_by("pk"):
                active.setdefault(qr.target_id, qr)
            for asset in page:
                asset._active_qr = active.get(asset.pk)
        return page

    def get_queryset(self):
        product = get_object_or_404(
            rbac.scope_by_action_or_local_staff(
                self.request.user,
                rbac.Action.VIEW_INVENTORY,
                InventoryProduct.objects.all(),
            ),
            pk=self.kwargs["product_pk"],
        )
        require_module(product.makerspace_id, "public_inventory")
        require_module(product.makerspace_id, "asset_units")
        require_action(self.request.user, rbac.Action.VIEW_INVENTORY, product.makerspace_id)
        assets = InventoryAsset.objects.select_related("product", "box", "makerspace").filter(
            product=product, makerspace_id=product.makerspace_id,
        )
        if term := (self.request.query_params.get("q") or "").strip()[:100]:
            assets = assets.filter(Q(asset_tag__icontains=term) | Q(serial_number__icontains=term))
        return assets.order_by("asset_tag", "id")


class InventoryAssetDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="Update an individual asset",
        request=InventoryAssetAdminUpdateSerializer,
        responses={200: InventoryAssetAdminSerializer, **errors(400, 401, 403, 404)},
    )
    def patch(self, request, pk, *args, **kwargs):
        asset = get_object_or_404(
            rbac.scope_by_action_or_local_staff(
                request.user,
                rbac.Action.VIEW_INVENTORY,
                InventoryAsset.objects.select_related("product", "makerspace", "box"),
            ),
            pk=pk,
        )
        require_module(asset.makerspace_id, "public_inventory")
        require_module(asset.makerspace_id, "asset_units")
        require_action(request.user, rbac.Action.VIEW_INVENTORY, asset.makerspace_id)
        require_action(request.user, rbac.Action.EDIT_INVENTORY, asset.makerspace_id)
        if asset.product.tracking_mode != TrackingMode.INDIVIDUAL:
            raise ValidationError(gettext("Asset edits are only for individual-tracked products."))
        if asset.status in {InventoryAsset.Status.ISSUED, InventoryAsset.Status.RESERVED}:
            raise ValidationError(gettext("Cannot edit an asset that is currently issued or reserved."))

        serializer = InventoryAssetAdminUpdateSerializer(
            asset,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            require_module_locked(asset.makerspace_id, "asset_units")
            locked_asset = (
                lock_related_makerspaces(
                    InventoryAsset.objects.select_related('product', 'makerspace')
                    .filter(pk=asset.pk, makerspace_id=asset.makerspace_id), role="write",
                    no_key=True,
                ).select_for_update(of=('self', 'product')).get()
            )
            # Re-check under the row lock: the asset may have been issued/reserved
            # (or otherwise changed) between the initial read and acquiring the lock.
            if locked_asset.product.tracking_mode != TrackingMode.INDIVIDUAL:
                raise ValidationError(gettext("Asset edits are only for individual-tracked products."))
            if locked_asset.status in {
                InventoryAsset.Status.ISSUED,
                InventoryAsset.Status.RESERVED,
            }:
                raise ValidationError(gettext("Cannot edit an asset that is currently issued or reserved."))
            serializer.instance = locked_asset
            asset = serializer.save()
            audit.record(
                request.user,
                "inventory.asset_updated",
                makerspace=asset.makerspace,
                target=asset,
                meta={
                    "product_id": asset.product_id,
                    "fields": sorted(serializer.validated_data.keys()),
                },
            )
        return Response(InventoryAssetAdminSerializer(asset).data)


class InventoryAssetStatusActionView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="Move a specific individual asset to or from the fix shelf",
        request=InventoryAssetStatusActionSerializer,
        responses={200: InventoryAssetAdminSerializer,
                   **errors(400, 401, 403, 404, 409, e400="Invalid input or invalid_asset_status.")},
    )
    def post(self, request, pk, *args, **kwargs):
        asset = get_object_or_404(
            rbac.scope_by_action_or_local_staff(
                request.user,
                rbac.Action.VIEW_INVENTORY,
                InventoryAsset.objects.select_related("product", "makerspace", "box"),
            ),
            pk=pk,
        )
        require_module(asset.makerspace_id, "public_inventory")
        require_module(asset.makerspace_id, "asset_units")
        require_action(request.user, rbac.Action.VIEW_INVENTORY, asset.makerspace_id)
        require_action(request.user, rbac.Action.EDIT_INVENTORY, asset.makerspace_id)
        if asset.product.tracking_mode != TrackingMode.INDIVIDUAL:
            raise ValidationError(gettext("Asset fix actions are only for individual-tracked products."))

        serializer = InventoryAssetStatusActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data["action"]
        target_status = (
            InventoryAsset.Status.MAINTENANCE
            if action == "shelve"
            else InventoryAsset.Status.AVAILABLE
        )
        try:
            with transaction.atomic():
                require_module_locked(asset.makerspace_id, "asset_units")
                locked_asset = get_object_or_404(
                    InventoryAsset.objects.select_for_update(of=("self",)).select_related("product"),
                    pk=asset.pk, makerspace_id=asset.makerspace_id,
                )
                if locked_asset.product.tracking_mode != TrackingMode.INDIVIDUAL:
                    raise ValidationError(gettext("Asset fix actions are only for individual-tracked products."))
                _require_fix_shelf_status(locked_asset, action)
                availability.move_asset_status(locked_asset, target_status)
                audit.record(
                    request.user,
                    f"inventory.asset_needs_fix_{action}",
                    makerspace=locked_asset.makerspace,
                    target=locked_asset,
                    meta={"product_id": locked_asset.product_id, "asset_tag": locked_asset.asset_tag},
                )
        except availability.UnitReserved as exc:
            raise TrackingConversionRefused("unit_reserved", str(exc)) from exc
        except availability.InsufficientStock as exc:
            raise ValidationError(str(exc)) from exc
        locked_asset.refresh_from_db()
        return Response(InventoryAssetAdminSerializer(locked_asset).data)


def _require_fix_shelf_status(asset, action):
    if action == "shelve" and asset.status not in {InventoryAsset.Status.AVAILABLE, InventoryAsset.Status.DAMAGED}:
        raise ValidationError(
            {"detail": gettext("Only available or damaged assets can be moved to the fix shelf.")},
            code="invalid_asset_status",
        )
    if action == "repair" and asset.status != InventoryAsset.Status.MAINTENANCE:
        raise ValidationError(
            {"detail": gettext("Only assets on the fix shelf can be moved back to inventory.")},
            code="invalid_asset_status",
        )


class InventoryAssetRetireView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="Retire an individual asset and revoke its active QR label",
        request=None,
        responses={200: InventoryAssetAdminSerializer, **errors(
            400, 401, 403, 404, 409, 423,
            e400="Invalid request or individual_tracking_required.",
            e409="asset_in_use, asset_retired, unit_reserved or asset_retirement_blocked.",
        )},
    )
    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        asset = get_object_or_404(
            rbac.scope_by_action_or_local_staff(request.user, rbac.Action.EDIT_INVENTORY, InventoryAsset.objects.all()),
            pk=pk,
        )
        require_module(asset.makerspace_id, "public_inventory")
        space = require_module_locked(asset.makerspace_id, "asset_units")
        require_action(request.user, rbac.Action.EDIT_INVENTORY, space.pk)
        qr = QrCode.objects.select_for_update().filter(
            makerspace=space, target_type=QrCode.TargetType.ASSET, target_id=pk, status=QrCode.Status.ACTIVE,
        ).first()
        asset = get_object_or_404(InventoryAsset.objects.select_for_update(), pk=pk, makerspace=space)
        product = InventoryProduct.objects.select_for_update().get(pk=asset.product_id, makerspace=space)
        if product.tracking_mode != TrackingMode.INDIVIDUAL:
            raise ValidationError(
                {"detail": gettext("Only individual-tracked units can be retired.")},
                code="individual_tracking_required",
            )
        if asset.status == InventoryAsset.Status.RETIRED:
            raise Conflict(gettext("This unit is already retired."), code="asset_retired")
        if (
            asset.status in {InventoryAsset.Status.RESERVED, InventoryAsset.Status.ISSUED}
            or asset_has_open_reviewed_request(asset)
            or asset_has_active_public_loan(asset)
            or (qr is not None and qr_has_active_loan(space, qr))
        ):
            raise Conflict(gettext("Cannot retire a unit that is reserved or out on loan."), code="asset_in_use")
        previous_status = asset.status
        try:
            availability.retire_individual_asset(asset, product)
        except availability.UnitReserved as exc:
            raise Conflict(str(exc), code="unit_reserved") from exc
        except availability.InsufficientStock as exc:
            raise Conflict(str(exc), code="asset_retirement_blocked") from exc
        if qr is not None:
            revoke_qr_code(request.user, qr)
        audit.record(
            request.user, "inventory.asset_retired", makerspace=space, target=asset,
            meta={"product_id": product.pk, "previous_status": previous_status, "qr_id": qr.pk if qr else None},
        )
        return Response(InventoryAssetAdminSerializer(asset).data)
