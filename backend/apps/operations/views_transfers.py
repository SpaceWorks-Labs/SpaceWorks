from contextlib import nullcontext

from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.response import Response

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action, gate_local_any_action, require_action
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import module_off, require_module
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.models import Makerspace
from apps.operations import services
from apps.operations.models import StockTransfer
from apps.operations.serializers import GenericObjectSerializer, StockTransferCreateSerializer, StockTransferSerializer
from apps.tenant_rls.context import tenant_context


OPERATION_ERROR_RESPONSES = {
    400: OpenApiResponse(GenericObjectSerializer, description="Invalid request."),
    401: OpenApiResponse(description="Authentication credentials were not provided."),
    403: OpenApiResponse(description="Permission denied."),
    404: OpenApiResponse(description="Not found."),
}


@extend_schema_view(
    get=extend_schema(tags=["Stock transfers"], summary="List stock transfers", request=None, responses={200: StockTransferSerializer(many=True), **OPERATION_ERROR_RESPONSES}),
    post=extend_schema(
        tags=["Stock transfers"], summary="Create stock transfer", request=StockTransferCreateSerializer,
        description="An identical replay with the same idempotency key returns the original 201 response.",
        responses={
            **OPERATION_ERROR_RESPONSES,
            201: StockTransferSerializer,
            400: OpenApiResponse(GenericObjectSerializer, description="Invalid request, asset_on_loan, or invalid_transfer_status."),
            409: OpenApiResponse(ErrorSerializer, description="Idempotency key reused with a different payload or loan-owned target status."),
        },
    ),
)
class StockTransferListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsActiveStaff]

    def get_serializer_class(self):
        return StockTransferCreateSerializer if self.request.method == "POST" else StockTransferSerializer

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        gate_local_action(self.request.user, rbac.Action.VIEW_INVENTORY, Makerspace.objects.all(), field="id",
                          pk=makerspace_id, before=lambda sid: require_module(sid, "stock_transfers"))
        require_module(makerspace_id, "stock_transfers")
        return StockTransfer.objects.filter(Q(source_makerspace_id=makerspace_id) | Q(destination_makerspace_id=makerspace_id)).prefetch_related("lines").order_by("-created_at")

    def create(self, request, *args, **kwargs):
        makerspace = gate_local_any_action(
            request.user, (rbac.Action.EDIT_INVENTORY, rbac.Action.TRANSFER_STOCK), Makerspace.objects.all(),
            field="id", pk=self.kwargs["makerspace_id"], before=lambda sid: require_module(sid, "stock_transfers"),
        )
        require_module(makerspace, "stock_transfers")
        # Validate the payload BEFORE the RBAC branch so we can tell an intra-makerspace
        # relocation (allowed for EDIT_INVENTORY holders) from a cross-makerspace move
        # (superadmin-only, since it deducts/credits stock across tenants) — and so no
        # service side effects run for a request the actor isn't allowed to make.
        serializer = StockTransferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        destination_makerspace_id = (
            serializer.validated_data.get("destination_makerspace_id") or makerspace.id
        )
        is_cross = destination_makerspace_id != makerspace.id
        if is_cross:
            require_action(request.user, rbac.Action.TRANSFER_STOCK, makerspace.id)
            require_action(
                request.user,
                rbac.Action.TRANSFER_STOCK,
                destination_makerspace_id,
            )
        else:
            require_action(request.user, rbac.Action.EDIT_INVENTORY, makerspace.id)
        transfer = services.apply_stock_transfer(request.user, makerspace, serializer.validated_data)
        return Response(StockTransferSerializer(transfer).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(tags=["Stock transfers"], summary="Retrieve stock transfer", request=None, responses={200: StockTransferSerializer, **OPERATION_ERROR_RESPONSES}),
)
class StockTransferDetailView(generics.RetrieveAPIView):
    serializer_class = StockTransferSerializer
    permission_classes = [IsActiveStaff]

    def get_queryset(self):
        queryset = StockTransfer.objects.prefetch_related("lines")
        scope = rbac.makerspaces_for_action(self.request.user, rbac.Action.VIEW_INVENTORY)
        if scope is rbac.ALL:
            return queryset
        if not scope:
            return queryset.none()
        return queryset.filter(Q(source_makerspace_id__in=scope) | Q(destination_makerspace_id__in=scope))

    def get_object(self):
        # The request is bound to the source space, which hides the destination staff's own role from them.
        # Read under exactly the spaces this one transfer names; the action check below still decides.
        ends = StockTransfer.objects.filter(pk=self.kwargs["pk"]).values_list(
            "makerspace_id", "source_makerspace_id", "destination_makerspace_id").first()
        with tenant_context(set(ends) - {None}, label="stock.transfer_detail") if ends else nullcontext():
            return self._readable_transfer()

    def _readable_transfer(self):
        # 593: local staff without the action get 403, but the module's 404 answers first (673). Source or destination
        # staff holding the action already see the row through get_queryset(); only everyone else meets the gate (1102).
        if not self.get_queryset().filter(pk=self.kwargs["pk"]).exists():
            gate_local_action(self.request.user, rbac.Action.VIEW_INVENTORY, StockTransfer.objects.all(), pk=self.kwargs["pk"],
                              before=lambda sid: require_module(sid, "stock_transfers"))
        transfer = super().get_object()
        visible = rbac.makerspaces_for_action(self.request.user, rbac.Action.VIEW_INVENTORY)
        endpoints = {transfer.source_makerspace_id, transfer.destination_makerspace_id} - {None}
        # Historical rows may predate endpoint population; preserve owner visibility.
        if not endpoints:
            endpoints = {transfer.makerspace_id}
        if visible is not rbac.ALL:
            endpoints &= set(visible)
        spaces = Makerspace.objects.filter(pk__in=endpoints)
        if not any(module_enabled(space, "stock_transfers") for space in spaces):
            raise module_off("stock_transfers")
        return transfer
