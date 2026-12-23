from django.utils.translation import gettext
from django.http import HttpResponse
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema, extend_schema_view
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action, require_action
from apps.audit import services as audit
from apps.boxes.access import require_labelable_asset
from apps.boxes.models import QrCode
from apps.boxes.serializers import QrCodeSerializer
from apps.inventory.models import InventoryAsset, InventoryProduct
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module, require_module_locked
from apps.makerspaces.models import Makerspace
from apps.openapi_errors import errors
from apps.operations import qr_zip, services
from apps.operations.models import QrPrintBatch
from apps.operations.services_qr_assets import generate_assets_response
from apps.operations.serializers import (
    AssetGenerateResultSerializer,
    AssetGenerateSerializer,
    EmptySerializer,
    QrPrintBatchCreateSerializer,
    QrPrintBatchDetailSerializer,
    QrPrintBatchItemCreateSerializer,
    QrPrintBatchItemResultSerializer,
    QrPrintBatchSerializer,
)

QR_MUTATION_ERRORS = {
    code: OpenApiResponse(response={
        "oneOf": [{"type": "object", "additionalProperties": True},
                  {"type": "array", "items": {"type": "string"}}],
    }, description=description)
    for code, description in (
        (400, "Invalid input."),
        (401, "Authentication required."), (403, "QR management permission required."),
        (404, "Batch or inventory target not in scope, or the module is turned off."), (423, "Tenant frozen for migration."),
    )
}
QR_MUTATION_ERRORS[409] = OpenApiResponse(
    ErrorSerializer, description="Non-draft print batch; code=invalid_transition.")


@extend_schema_view(
    get=extend_schema(tags=["QR print batches"], summary="List QR print batches", request=None, responses={200: QrPrintBatchSerializer(many=True)}),
    post=extend_schema(tags=["QR print batches"], summary="Create QR print batch", request=QrPrintBatchCreateSerializer,
                       responses={201: QrPrintBatchSerializer, **QR_MUTATION_ERRORS}),
)
class QrPrintBatchListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsActiveStaff]

    def get_serializer_class(self):
        return QrPrintBatchCreateSerializer if self.request.method == "POST" else QrPrintBatchSerializer

    def get_queryset(self):
        makerspace_id = self.kwargs["makerspace_id"]
        gate_local_action(self.request.user, rbac.Action.MANAGE_QR, Makerspace.objects.all(), field="id",
                          pk=makerspace_id, before=lambda sid: require_module(sid, "qr_print_batches"))
        require_module(makerspace_id, "qr_print_batches")
        return QrPrintBatch.objects.filter(makerspace_id=makerspace_id).order_by("-created_at")

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        makerspace = gate_local_action(request.user, rbac.Action.MANAGE_QR, Makerspace.objects.all(), field="id",
                                      pk=self.kwargs["makerspace_id"],
                                      before=lambda sid: require_module(sid, "qr_print_batches"))
        require_module(makerspace, "qr_print_batches")
        serializer = QrPrintBatchCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        makerspace = require_module_locked(makerspace, "qr_print_batches")
        require_action(request.user, rbac.Action.MANAGE_QR, makerspace.pk)
        batch = QrPrintBatch.objects.create(makerspace=makerspace, title=serializer.validated_data["title"], created_by=request.user)
        audit.record(request.user, "qr_print_batch.created", makerspace=makerspace, target=batch)
        return Response(QrPrintBatchSerializer(batch).data, status=status.HTTP_201_CREATED)


@extend_schema_view(
    get=extend_schema(tags=["QR print batches"], summary="Retrieve QR print batch", request=None, responses={200: QrPrintBatchDetailSerializer}),
)
class QrPrintBatchDetailView(generics.RetrieveAPIView):
    serializer_class = QrPrintBatchDetailSerializer
    permission_classes = [IsActiveStaff]

    def get_queryset(self):
        return rbac.scope_by_action(self.request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.prefetch_related("items__qr_code"))

    def get_object(self):
        # 593: local staff without the action get 403, but the module's 404 answers first (673).
        gate_local_action(self.request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all(), pk=self.kwargs["pk"],
                          before=lambda sid: require_module(sid, "qr_print_batches"))
        batch = super().get_object()
        require_module(batch.makerspace, "qr_print_batches")
        return batch


class QrPrintBatchItemView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = QrPrintBatchItemCreateSerializer

    @extend_schema(tags=["QR print batches"], summary="Add QR code to draft print batch",
                   request=QrPrintBatchItemCreateSerializer, responses={
                       201: QrPrintBatchItemResultSerializer, **QR_MUTATION_ERRORS,
                       400: OpenApiResponse(description="Invalid input, including asset_retired for a retired unit."),
                   })
    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        # 593: local staff without the action get 403 after the module's 404 (673); strangers and missing rows 404.
        gate_local_action(request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "qr_print_batches"))
        batch = get_object_or_404(rbac.scope_by_action(request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all()), pk=pk)
        require_module(batch.makerspace, "qr_print_batches")
        serializer = QrPrintBatchItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        space = require_module_locked(batch.makerspace_id, "qr_print_batches")
        require_action(request.user, rbac.Action.MANAGE_QR, space.pk)
        qr = get_object_or_404(QrCode, pk=serializer.validated_data["qr_code_id"], makerspace=batch.makerspace)
        # Container (box) labels print through batches too (persona-fx-lending F2); member cards never do.
        if qr.target_type not in {QrCode.TargetType.PRODUCT, QrCode.TargetType.ASSET, QrCode.TargetType.BOX}:
            raise ValidationError(gettext("QR print batches only accept inventory item, unit or container QR codes."))
        item = services.add_qr_to_batch(
            batch,
            qr,
            serializer.validated_data.get("label_text", ""),
            serializer.validated_data.get("sort_order"),
        )
        audit.record(request.user, "qr_print_batch.item_saved", makerspace=batch.makerspace,
                     target=batch, meta={"item_count": batch.items.count()})
        return Response({"id": item.id}, status=status.HTTP_201_CREATED)


class QrPrintBatchDownloadView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = EmptySerializer

    @extend_schema(
        tags=["QR print batches"],
        summary="Download QR print batch as a ZIP of captioned SVGs",
        request=None,
        responses={(200, "application/zip"): OpenApiTypes.BINARY},
    )
    def get(self, request, pk, *args, **kwargs):
        # 593: local staff without the action get 403, but the module's 404 answers first (673).
        gate_local_action(request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.all(), pk=pk,
                          before=lambda sid: require_module(sid, "qr_print_batches"))
        batch = get_object_or_404(rbac.scope_by_action(request.user, rbac.Action.MANAGE_QR, QrPrintBatch.objects.prefetch_related("items__qr_code")), pk=pk)
        require_module(batch.makerspace, "qr_print_batches")
        data = qr_zip.build_batch_zip(batch)
        response = HttpResponse(data, content_type="application/zip")
        response["Content-Disposition"] = f'attachment; filename="qr-batch-{batch.id}.zip"'
        return response


class AssetGenerateView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = AssetGenerateSerializer

    @extend_schema(
        tags=["Asset units"], summary="Generate asset units and QR labels", request=AssetGenerateSerializer,
        description=("With add_units=true, create and label exactly count new units. By default, label "
                     "existing unlabelled units first. A keyed retry by the same actor replays the original result."),
        parameters=[OpenApiParameter(
            "Idempotency-Key", {"type": "string", "minLength": 1, "maxLength": 128},
            OpenApiParameter.HEADER, description="Required when add_units is true. Use visible ASCII characters.",
        )],
        responses={
            201: AssetGenerateResultSerializer, **QR_MUTATION_ERRORS,
            400: OpenApiResponse(description="Invalid body, idempotency_key_required, invalid_idempotency_key or limit_reached."),
            409: OpenApiResponse(ErrorSerializer, description=(
                "convert_first, invalid_transition, idempotency_key_reused or idempotency_result_unavailable."
            )),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        # Local staff without MANAGE_QR resolve the row and get the precise 403 (593), after the switch.
        product = get_object_or_404(
            rbac.scope_by_action_or_local_staff(request.user, rbac.Action.MANAGE_QR, InventoryProduct.objects.all()), pk=pk)
        require_module(product.makerspace, "asset_units")
        require_action(request.user, rbac.Action.MANAGE_QR, product.makerspace_id)
        serializer = AssetGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = generate_assets_response(
            request.user, product, serializer.validated_data, request.headers.get("Idempotency-Key"),
        )
        return Response(result, status=status.HTTP_201_CREATED)


class AssetQrView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = EmptySerializer

    @extend_schema(tags=["Asset units"], summary="Create asset QR code", request=EmptySerializer, responses={
        201: QrCodeSerializer, **errors(401, 403, 404, 423),
        400: OpenApiResponse(ErrorSerializer, description="asset_retired: the unit has been retired."),
    })
    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        asset = get_object_or_404(
            rbac.scope_by_action_or_local_staff(request.user, rbac.Action.MANAGE_QR, InventoryAsset.objects.all()), pk=pk)
        space = require_module_locked(asset.makerspace_id, "asset_units")
        require_action(request.user, rbac.Action.MANAGE_QR, space.pk)
        asset = get_object_or_404(InventoryAsset.objects.select_for_update(), pk=pk, makerspace=space)
        require_labelable_asset(asset)
        qr, created = QrCode.objects.get_or_create(
            makerspace=space,
            target_type=QrCode.TargetType.ASSET,
            target_id=asset.id,
            status=QrCode.Status.ACTIVE,
            defaults={"created_by": request.user},
        )
        if created:  # A new active QR identity, audited like the tool and box QR paths.
            audit.record(request.user, "qr.asset_created", makerspace=asset.makerspace, target=qr)
        return Response(QrCodeSerializer(qr).data, status=status.HTTP_201_CREATED)
