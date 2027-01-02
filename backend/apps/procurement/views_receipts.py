from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.http import Http404
from apps.core.lock_order import lock_makerspace_rows
from apps.accounts.bare_lookup import get_object_or_404, get_or_bare_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff
from apps.audit import services as audit
from apps.constants import PRIVATE_NO_STORE_HEADERS
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.makerspaces import limits
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.procurement import access, storage
from apps.procurement.models import ToBuyItem, ToBuyReceipt
from apps.procurement.serializers import (
    ToBuyReceiptFinalizeSerializer,
    ToBuyReceiptPresignSerializer,
    ToBuyReceiptSerializer,
    ToBuyReceiptUploadResponseSerializer,
    ToBuyReceiptUrlSerializer,
)
from apps.procurement.views_common import (
    PROCUREMENT_ERROR_RESPONSES, refuse_without_stream, require_item_switch,
)

UPLOAD_ERRORS = {
    **PROCUREMENT_ERROR_RESPONSES,
    400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
    409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
}


def resolve_item(user, pk):
    refuse_without_stream(user, pk)
    makerspace_id = ToBuyItem.objects.filter(pk=pk).values_list(
        "makerspace_id", flat=True
    ).first()
    if makerspace_id is None:
        raise Http404()
    item = get_or_bare_404(
        access.scope_items(
            ToBuyItem.objects.select_related("makerspace", "machine_type"),
            user,
            makerspace_id,
        ),
        pk=pk,
    )
    require_item_switch(item)
    return item


def resolve_receipt(user, pk):
    item_id = ToBuyReceipt.objects.filter(pk=pk).values_list(
        "to_buy_item_id", flat=True
    ).first()
    if item_id is None:
        raise Http404()
    item = resolve_item(user, item_id)
    receipt = get_object_or_404(
        ToBuyReceipt.objects.select_related("uploaded_by"),
        pk=pk,
        to_buy_item=item,
    )
    require_item_switch(item)
    receipt.to_buy_item = item
    return receipt


def assert_can_manage(user, item):
    if not access.can_manage_kind(user, item.makerspace_id, item.kind):
        raise PermissionDenied()


@extend_schema(tags=["Procurement"])
class ToBuyReceiptPresignView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="Create a procurement receipt upload URL",
        request=ToBuyReceiptPresignSerializer,
        responses={
            201: ToBuyReceiptUploadResponseSerializer,
            400: OpenApiResponse(description="Invalid receipt upload request."),
            503: OpenApiResponse(description="Receipt storage is unavailable."),
            **UPLOAD_ERRORS,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        item = resolve_item(request.user, pk)
        assert_can_manage(request.user, item)
        serializer = ToBuyReceiptPresignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        content_type = storage.canonical_mime(data["content_type"], data["filename"])
        ext = storage.ext_for(content_type, data["filename"])
        object_key = storage.receipt_object_key(item.makerspace_id, ext, item_id=item.pk)
        limits.check_upload_headroom(item.makerspace)
        try:
            upload = storage.presigned_upload(object_key, content_type, **({"exact_bytes": serializer.validated_data.get("size")} if serializer.validated_data.get("size") is not None else {}))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(
            {"object_key": object_key, "upload": upload},
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Procurement"])
class ToBuyReceiptListCreateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="List procurement receipts for a to-buy item",
        responses={200: ToBuyReceiptSerializer(many=True), **PROCUREMENT_ERROR_RESPONSES},
    )
    def get(self, request, pk, *args, **kwargs):
        item = resolve_item(request.user, pk)
        receipts = item.receipts.select_related("uploaded_by").order_by("-created_at", "-id")
        return Response(ToBuyReceiptSerializer(receipts, many=True, context={"request": request}).data)

    @extend_schema(
        summary="Finalize an uploaded procurement receipt",
        request=ToBuyReceiptFinalizeSerializer,
        responses={
            201: ToBuyReceiptSerializer,
            400: OpenApiResponse(description="Invalid or duplicate procurement receipt."),
            503: OpenApiResponse(description="Receipt storage is unavailable."),
            **UPLOAD_ERRORS,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        item = resolve_item(request.user, pk)
        assert_can_manage(request.user, item)
        serializer = ToBuyReceiptFinalizeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        object_key = serializer.validated_data["object_key"]
        storage.assert_receipt_object_key_for_item(item, object_key)
        try:
            result = storage.finalize_receipt_upload(item, object_key)
        except StorageUnavailable:
            return storage_unavailable_response()
        try:
            with transaction.atomic():
                get_or_bare_404(lock_makerspace_rows((item.makerspace_id,), role="write", no_key=True))
                get_or_bare_404(ToBuyItem.objects.select_for_update(), pk=pk, makerspace_id=item.makerspace_id)
                item = resolve_item(request.user, pk)
                assert_can_manage(request.user, item)
                limits.charge_upload(item.makerspace, result.size, object_key=object_key)
                receipt = ToBuyReceipt.objects.create(
                    to_buy_item=item,
                    object_key=object_key,
                    size_bytes=result.size,
                    uploaded_by=request.user,
                )
                audit.record(
                    request.user, "procurement.receipt_added",
                    makerspace=item.makerspace, target=receipt,
                )
        except IntegrityError as exc:
            raise ValidationError({"object_key": gettext("This receipt is already attached.")}) from exc
        return Response(
            ToBuyReceiptSerializer(receipt).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["Procurement"])
class ToBuyReceiptUrlView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="Create a signed procurement receipt view URL",
        responses={
            200: ToBuyReceiptUrlSerializer,
            503: OpenApiResponse(description="Receipt storage is unavailable."),
            **PROCUREMENT_ERROR_RESPONSES,
        },
    )
    def get(self, request, pk, *args, **kwargs):
        receipt = resolve_receipt(request.user, pk)
        try:
            url = storage.presigned_get_url(receipt.object_key, filename=f"procurement-receipt-{receipt.pk}")
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response({"url": url}, headers=PRIVATE_NO_STORE_HEADERS)


@extend_schema(tags=["Procurement"])
class ToBuyReceiptDeleteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=None,
        summary="Delete a procurement receipt",
        responses={204: None, **PROCUREMENT_ERROR_RESPONSES},
    )
    @transaction.atomic
    def delete(self, request, pk, *args, **kwargs):
        from apps.procurement.services_bought import purchase_recorded
        from apps.procurement.views_items import _refuse_if_settled, ever_received

        receipt = resolve_receipt(request.user, pk)
        lock_makerspace_rows((receipt.to_buy_item.makerspace_id,), role="write", no_key=True).only('pk').get()
        item = get_object_or_404(ToBuyItem.objects.select_for_update(), pk=receipt.to_buy_item_id,
                                 makerspace_id=receipt.to_buy_item.makerspace_id)
        resolve_item(request.user, item.pk)
        assert_can_manage(request.user, item)
        if (ever_received(item) or item.moved_to_inventory_at is not None
                or purchase_recorded(item, lock=True)):
            _refuse_if_settled(item, "purchase_receipt_locked", "receipt", force=True)
        receipt = get_object_or_404(ToBuyReceipt.objects.select_for_update(), pk=pk, to_buy_item=item)
        audit.record(
            request.user,
            "procurement.receipt_removed",
            makerspace=item.makerspace,
            target=receipt,
            meta={"object_key": receipt.object_key},
        )
        receipt.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
