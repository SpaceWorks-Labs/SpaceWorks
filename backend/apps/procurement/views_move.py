from decimal import Decimal

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from apps.payments.money_fields import MoneyField
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.machines.access import can_manage_machine
from apps.makerspaces.guards import require_module
from apps.procurement import access, services
from apps.procurement.models import ToBuyItem
from apps.procurement.services_refill import refill_consumable
from apps.procurement.serializers import (
    MoveToInventoryRequestSerializer,
    MoveToPrintingRequestSerializer,
    ToBuyItemSerializer,
)
from apps.procurement.views_common import (
    PROCUREMENT_ERROR_RESPONSES,
    receipt_queryset_related,
    refuse_without_stream,
    require_item_switch,
)


class ToBuyMoveBaseView(APIView):
    permission_classes = [IsActiveStaff]

    def get_item(self, pk):
        refuse_without_stream(self.request.user, pk)
        makerspace_id = ToBuyItem.objects.filter(pk=pk).values_list(
            "makerspace_id", flat=True
        ).first()
        queryset = access.scope_items(
            receipt_queryset_related(ToBuyItem.objects.select_related("makerspace")),
            self.request.user,
            makerspace_id,
        ) if makerspace_id is not None else ToBuyItem.objects.none()
        item = _item_or_bare_404(queryset, pk)
        require_item_switch(item)
        if not access.can_manage_kind(self.request.user, item.makerspace_id, item.kind):
            raise PermissionDenied()
        return item

    def serialize_item(self, pk):
        item = get_object_or_404(receipt_queryset_related(ToBuyItem.objects.all()), pk=pk)
        return Response(ToBuyItemSerializer(item, context={"request": self.request}).data)


@extend_schema(tags=["Procurement"])
class ToBuyMoveToInventoryView(ToBuyMoveBaseView):
    @extend_schema(
        summary="Move a received hardware to-buy item into inventory",
        description="Creating an individually tracked item requires asset units. The request is refused with 400 module_disabled when that module is off.",
        request=MoveToInventoryRequestSerializer,
        responses={
            200: ToBuyItemSerializer, **PROCUREMENT_ERROR_RESPONSES,
            400: OpenApiResponse(ErrorSerializer, description="Invalid quantity, request fields, or asset_units module disabled."),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        item = self.get_item(pk)
        require_module(item.makerspace, "staff_admin")
        serializer = MoveToInventoryRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        services.move_to_inventory(
            request.user,
            item,
            mode=data["mode"],
            product_id=data.get("product_id"),
            quantity=data["quantity"],
            box_id=data.get("box"),
            category_id=data.get("category"),
            tracking_mode=data.get("tracking_mode"),
            is_public=data["is_public"],
            public_availability_mode=data["public_availability_mode"],
            show_public_count=data["show_public_count"],
            public_self_checkout_enabled=data["public_self_checkout_enabled"],
            name=data.get("name"),
            description=data.get("description", ""),
        )
        return self.serialize_item(pk)


class RefillConsumableRequestSerializer(serializers.Serializer):
    amount = MoneyField(max_digits=13, decimal_places=3, min_value=Decimal("0.001"))


@extend_schema(tags=["Procurement"])
class ToBuyRefillConsumableView(ToBuyMoveBaseView):
    @extend_schema(
        summary="Credit a received grams to-buy item back to its machine consumable",
        request=RefillConsumableRequestSerializer,
        responses={200: ToBuyItemSerializer, **PROCUREMENT_ERROR_RESPONSES},
    )
    def post(self, request, pk, *args, **kwargs):
        actor = request.user
        target = _item_or_bare_404(ToBuyItem.objects.only("makerspace_id", "kind", "source_consumable_id"), pk)
        if not rbac.can(actor, rbac.Action.MANAGE_MACHINES, target.makerspace_id):
            # A stream holder may have authority on the source machine itself.
            can_manage_source = (
                access.can_manage_kind(actor, target.makerspace_id, target.kind)
                and target.source_consumable_id is not None
                and can_manage_machine(actor, target.source_consumable.machine)
            )
            if not can_manage_source:
                def before_refusal(_space_id):
                    require_item_switch(target)
                    require_module(target.makerspace, "machines")

                deny_local(actor, target.makerspace_id, before=before_refusal)
        item = self.get_item(pk)
        require_module(item.makerspace, "machines")
        serializer = RefillConsumableRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        refill_consumable(request.user, item, serializer.validated_data["amount"])
        return self.serialize_item(pk)


@extend_schema(tags=["Procurement"])
class ToBuyMoveToPrintingView(ToBuyMoveBaseView):
    @extend_schema(
        summary="Move a received printing to-buy item into printing assets",
        request=MoveToPrintingRequestSerializer,
        responses={200: ToBuyItemSerializer, **PROCUREMENT_ERROR_RESPONSES},
    )
    def post(self, request, pk, *args, **kwargs):
        item = self.get_item(pk)
        require_module(item.makerspace, "machine_service")
        serializer = MoveToPrintingRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        target = data.pop("target")
        services.move_to_printing(request.user, item, target=target, data=data)
        return self.serialize_item(pk)


def _item_or_bare_404(queryset, pk):
    """The row, or a bare 404 -- the very body ``deny_local`` gives a foreign row.

    Django's stock "No ToBuyItem matches the given query." text would tell the caller that a missing id is missing
    and a foreign one is not (RECOVER-LEND, rule 1215). Defined last so no census line pin above it moves.
    """
    from django.http import Http404
    try:
        return get_object_or_404(queryset, pk=pk)
    except Http404:
        raise Http404 from None
