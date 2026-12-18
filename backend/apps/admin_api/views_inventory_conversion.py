"""Explicit quantity <-> individual conversion for one inventory product (decision 1091)."""

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.admin_api.serializers_inventory import InventoryProductAdminSerializer
from apps.inventory.models import InventoryAsset, InventoryProduct, TrackingMode
from apps.inventory.tracking_conversion import MAX_CONVERSION_UNITS, convert_tracking_mode
from apps.inventory.tracking_conversion_blockers import conversion_blockers
from apps.makerspaces.guards import require_module
from apps.openapi_errors import errors


class ConvertTrackingSerializer(serializers.Serializer):
    target = serializers.ChoiceField(choices=TrackingMode.choices)


class ConversionBlockerSerializer(serializers.Serializer):
    code = serializers.CharField()
    detail = serializers.CharField()
    count = serializers.IntegerField()


class ConversionPreviewSerializer(serializers.Serializer):
    current = serializers.CharField()
    target = serializers.CharField()
    units_to_create = serializers.IntegerField()
    units_to_retire = serializers.IntegerField()
    blockers = ConversionBlockerSerializer(many=True)
    allowed = serializers.BooleanField()


def _editable_product(request, pk):
    product = get_object_or_404(
        rbac.scope_by_action_or_local_staff(request.user, rbac.Action.VIEW_INVENTORY,
                                            InventoryProduct.objects.select_related("makerspace")), pk=pk)
    require_module(product.makerspace_id, "public_inventory")
    require_action(request.user, rbac.Action.VIEW_INVENTORY, product.makerspace_id)
    require_action(request.user, rbac.Action.EDIT_INVENTORY, product.makerspace_id)
    return product


class InventoryConvertTrackingView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ConvertTrackingSerializer

    @extend_schema(
        tags=["Admin inventory"], summary="Preview a tracking-mode conversion",
        description="What converting to the other mode would do and what blocks it. Read-only.",
        responses={200: ConversionPreviewSerializer, **errors(401, 403, 404)},
    )
    def get(self, request, pk, *args, **kwargs):
        product = _editable_product(request, pk)
        target = (TrackingMode.QUANTITY if product.tracking_mode == TrackingMode.INDIVIDUAL else TrackingMode.INDIVIDUAL)
        blockers = conversion_blockers(product, target)
        to_individual = target == TrackingMode.INDIVIDUAL
        if to_individual and product.total_quantity > MAX_CONVERSION_UNITS:
            blockers.append({"code": "conversion_unit_limit",
                             "detail": gettext("A conversion can create at most 500 units."),
                             "count": product.total_quantity})
        retire = 0 if to_individual else InventoryAsset.objects.filter(product=product).exclude(
            status=InventoryAsset.Status.RETIRED).count()
        return Response({"current": product.tracking_mode, "target": target,
                         "units_to_create": product.total_quantity if to_individual else 0,
                         "units_to_retire": retire, "blockers": blockers, "allowed": not blockers})

    @extend_schema(
        tags=["Admin inventory"], summary="Convert an item between quantity and individual tracking",
        description=("Audited and atomic. quantity -> individual creates exactly `total_quantity` units; "
                     "individual -> quantity retires the (all in-stock) units and revokes their QR codes. "
                     "400 `conversion_unit_limit` if more than 500 units would be created. "
                     "409 `conversion_blocked` names every blocker; 409 `already_target_mode` if nothing to do."),
        request=ConvertTrackingSerializer,
        responses={200: InventoryProductAdminSerializer, **errors(400, 401, 403, 404, 409, 423)},
    )
    def post(self, request, pk, *args, **kwargs):
        product = _editable_product(request, pk)
        serializer = ConvertTrackingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        converted = convert_tracking_mode(request.user, product, serializer.validated_data["target"])
        return Response(InventoryProductAdminSerializer(converted, context={"request": request}).data)
