"""Staff consumables screen API (MI-40): the merged list and the take-and-go use log."""

from collections.abc import Mapping

from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.list_options import page_schema
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.inventory import availability
from apps.inventory.consumables import consumable_item_row, consumable_rows
from apps.inventory.models import InventoryProduct
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import Makerspace
from apps.constants import MAX_SAFE_JSON_INTEGER

ERRORS = {code: ErrorSerializer for code in (400, 401, 403, 404)}


class ConsumableRowSerializer(serializers.Serializer):
    source = serializers.ChoiceField(choices=["item", "machine", "pool"])
    id = serializers.IntegerField()
    name = serializers.CharField()
    machine_id = serializers.IntegerField(allow_null=True)
    machine_name = serializers.CharField(allow_blank=True)
    unit = serializers.CharField()
    remaining = serializers.CharField()
    threshold = serializers.CharField(allow_null=True)
    status = serializers.ChoiceField(choices=["ok", "low"])
    open_to_buy_id = serializers.IntegerField(allow_null=True)
    replayed = serializers.BooleanField(required=False)


class ConsumableUseSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=100000)
    note = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")
    operation_id = serializers.UUIDField(required=False)
    allocation_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=MAX_SAFE_JSON_INTEGER)
    plan_id = serializers.IntegerField(required=False, allow_null=True, min_value=1, max_value=MAX_SAFE_JSON_INTEGER)

    def validate(self, attrs):
        linked = any(key in self.initial_data for key in ("operation_id", "allocation_id", "plan_id"))
        if linked and ("operation_id" not in attrs or (attrs.get("allocation_id") is None) == (attrs.get("plan_id") is None)):
            raise serializers.ValidationError(gettext("A linked use requires an operation ID and exactly one source."))
        return attrs


class ConsumableUseConflict(APIException):
    status_code = 409
    default_code = "operation_conflict"
    default_detail = "Consumable operation cannot be completed."


class LinkedUseAcknowledgement(serializers.Serializer):
    status = serializers.ChoiceField(choices=["recorded"])
    replayed = serializers.BooleanField()


class ConsumablePagination(PageNumberPagination):
    page_size = 24


def _space(actor, makerspace_id):
    space = get_object_or_404(rbac.scope_by_makerspace(actor, Makerspace.objects.all(), makerspace_field="id"),
                              pk=makerspace_id)
    require_module(space, "staff_admin")
    from apps.makerspaces.folded_capabilities import require_capability
    require_capability(space, "inventory.consumables")
    return space


class ConsumableListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(operation_id="api_v1_admin_makerspace_consumables_list",
        tags=["Admin inventory"], summary="List consumables across items, machines and pools",
        parameters=[OpenApiParameter("status", str, enum=["low", "ok"], required=False)],
        responses={200: page_schema("ConsumableRowPage", ConsumableRowSerializer), **ERRORS},
    )
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = consumable_rows(request.user, space, status=request.query_params.get("status"))
        paginator = ConsumablePagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(ConsumableRowSerializer(page, many=True).data)


class ConsumableUseView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"], summary="Log units of an item consumable as used",
        description="Linked use (operation_id, allocation_id or plan_id) requires an account session.",
        request=ConsumableUseSerializer, responses={200: PolymorphicProxySerializer(
          component_name="ConsumableUseResult", serializers=[ConsumableRowSerializer, LinkedUseAcknowledgement],
          resource_type_field_name=None),
          409: ErrorSerializer, 423: ErrorSerializer, **ERRORS},
    )
    def post(self, request, makerspace_id, pk):
        # A linked operation is a full-session feature, even for malformed inputs.
        # Check authenticated middleware context rather than client-supplied headers.
        if (isinstance(request.data, Mapping)
                and any(key in request.data for key in ("operation_id", "allocation_id", "plan_id"))
                and (getattr(request, "api_client", None) is not None
                     or getattr(request, "person_credential", None) is not None)):
            raise PermissionDenied(gettext("Linked consumable use requires an account session."))
        space = _space(request.user, makerspace_id)
        require_action(request.user, rbac.Action.EDIT_INVENTORY, space.pk)
        serializer = ConsumableUseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        note = data["note"].strip()
        if "operation_id" in data:
            from apps.inventory.equipment_use_service import UseConflict, linked_use
            kind = "allocation" if data.get("allocation_id") is not None else "plan"
            source_id = data["allocation_id"] if kind == "allocation" else data["plan_id"]
            try:
                product, _adjustment, replayed = linked_use(
                    actor=request.user, makerspace_id=space.pk, product_id=pk, operation_id=data["operation_id"],
                    source_kind=kind, source_id=source_id, quantity=data["quantity"], note=note,
                )
            except UseConflict as exc:
                error = ConsumableUseConflict()
                error.detail = {"code": str(exc), "detail": error.default_detail}
                raise error from exc
            except availability.InsufficientStock as exc:
                raise ValidationError({"quantity": str(exc)}) from exc
            return Response({"status": "recorded", "replayed": replayed})
        product = get_object_or_404(rbac.scope_by_action(
            request.user, rbac.Action.EDIT_INVENTORY,
            InventoryProduct.objects.filter(makerspace=space, is_archived=False)), pk=pk)
        if not product.is_consumable:
            raise PermissionDenied(gettext("Only consumables can be logged as used."))
        try:
            product = availability.consume_available(
                product, data["quantity"],
                reason=f"Consumable used{': ' + note if note else ''}", actor=request.user)
        except availability.InsufficientStock as exc:
            raise ValidationError({"quantity": str(exc)}) from exc
        row = consumable_item_row(request.user, space, product)
        return Response(ConsumableRowSerializer(row).data)
