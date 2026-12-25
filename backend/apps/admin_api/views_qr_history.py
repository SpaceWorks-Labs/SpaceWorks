from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from django.shortcuts import get_object_or_404

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.boxes.models import QrCode
from apps.boxes.scan_history import qr_history
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.makerspaces.guards import require_module
from apps.openapi_errors import errors


class QrHistoryItemSerializer(serializers.Serializer):
    id = serializers.CharField()
    source = serializers.CharField()
    context = serializers.CharField()
    actor = serializers.IntegerField(allow_null=True)
    created_at = serializers.DateTimeField()


class ProductQrHistorySerializer(serializers.Serializer):
    product = serializers.IntegerField()
    scans = QrHistoryItemSerializer(many=True)


class AssetQrHistorySerializer(serializers.Serializer):
    asset = serializers.IntegerField()
    scans = QrHistoryItemSerializer(many=True)


class ProductQrHistoryView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="List QR scan history for an inventory product",
        description="Returns up to 500 scans, newest first.",
        responses={200: ProductQrHistorySerializer, **errors(401, 403, 404)},
    )
    def get(self, request, pk, *args, **kwargs):
        product = get_object_or_404(
            rbac.scope_by_action_or_local_staff(
                request.user,
                rbac.Action.VIEW_INVENTORY,
                InventoryProduct.objects.select_related("makerspace"),
            ),
            pk=pk,
        )
        require_module(product.makerspace_id, "public_inventory")
        require_action(request.user, rbac.Action.VIEW_INVENTORY, product.makerspace_id)
        return Response(
            {
                "product": product.id,
                "scans": qr_history(
                    request.user,
                    product.makerspace_id,
                    QrCode.TargetType.PRODUCT,
                    product.id,
                ),
            }
        )


class AssetQrHistoryView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="List QR scan history for an inventory asset",
        description="Returns up to 500 scans, newest first.",
        responses={200: AssetQrHistorySerializer, **errors(401, 403, 404)},
    )
    def get(self, request, pk, *args, **kwargs):
        asset = get_object_or_404(
            rbac.scope_by_action_or_local_staff(
                request.user,
                rbac.Action.VIEW_INVENTORY,
                InventoryAsset.objects.select_related("makerspace", "product"),
            ),
            pk=pk,
        )
        require_module(asset.makerspace_id, "public_inventory")
        require_module(asset.makerspace_id, "asset_units")
        require_action(request.user, rbac.Action.VIEW_INVENTORY, asset.makerspace_id)
        return Response(
            {
                "asset": asset.id,
                "scans": qr_history(
                    request.user,
                    asset.makerspace_id,
                    QrCode.TargetType.ASSET,
                    asset.id,
                ),
            }
        )
