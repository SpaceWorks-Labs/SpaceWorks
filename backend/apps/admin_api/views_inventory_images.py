from django.utils.translation import gettext
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework import status
from rest_framework.views import APIView

from apps.core.lock_order import lock_related_makerspaces
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.admin_api.serializers_inventory import (
    InventoryProductAdminSerializer,
    PublicImageAttachRequestSerializer,
    PublicImageUploadRequestSerializer,
    PublicImageUploadResponseSerializer,
)
from apps.audit import services as audit
from apps.inventory import public_image_storage
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.inventory.models import InventoryProduct
from apps.makerspaces.guards import require_module
from apps.makerspaces.limits import charge_upload
from apps.openapi_errors import errors


class InventoryProductImageView(APIView):
    permission_classes = [IsActiveStaff]

    def _product(self, request, pk):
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
        require_action(request.user, rbac.Action.EDIT_INVENTORY, product.makerspace_id)
        return product

    @extend_schema(
        tags=["Admin inventory"],
        summary="Create an inventory product image upload URL",
        request=PublicImageUploadRequestSerializer,
        responses={
            **errors(401, 403, 404),
            201: PublicImageUploadResponseSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
            503: OpenApiResponse(description="Public image storage is unavailable."),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        product = self._product(request, pk)
        serializer = PublicImageUploadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        content_type = serializer.validated_data["content_type"]
        ext = public_image_storage.ext_for(
            content_type,
            serializer.validated_data["filename"],
        )
        object_key = public_image_storage.build_object_key(
            "items",
            product.makerspace_id,
            ext,
        )
        from apps.makerspaces.limits import check_upload_headroom
        check_upload_headroom(product.makerspace)  # #234: refuse before the upload when storage is full
        try:
            upload = public_image_storage.presigned_upload(object_key, content_type, **({"exact_bytes": serializer.validated_data.get("size")} if serializer.validated_data.get("size") is not None else {}))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(
            PublicImageUploadResponseSerializer({"object_key": object_key, **upload}).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=["Admin inventory"],
        summary="Attach an uploaded image to an inventory product",
        request=PublicImageAttachRequestSerializer,
        responses={
            **errors(401, 403, 404),
            200: InventoryProductAdminSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
            503: OpenApiResponse(description="Public image storage is unavailable."),
        },
    )
    @transaction.atomic
    def put(self, request, pk, *args, **kwargs):
        product = self._product(request, pk)
        serializer = PublicImageAttachRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        object_key = serializer.validated_data["object_key"]
        expected_prefix = f"items/{product.makerspace_id}/"
        if not object_key.startswith(expected_prefix):
            raise ValidationError({"object_key": gettext("Image object key is outside this makerspace.")})
        if not public_image_storage.is_safe_object_key(object_key):
            raise ValidationError({"object_key": gettext("Invalid image object key.")})
        if object_key == product.image_key:
            return Response(InventoryProductAdminSerializer(product).data)
        if object_key and public_image_storage.public_image_key_in_use(
            product.makerspace_id,
            object_key,
            product_id=product.pk,
        ):
            raise ValidationError({"object_key": gettext("This image is already in use.")})
        try:
            result = public_image_storage.finalize_upload(object_key)
        except StorageUnavailable:
            return storage_unavailable_response()
        if result.status != "ok":
            if result.status in {"empty", "too_large"}:
                public_image_storage.delete_object(object_key)
                public_image_storage.delete_object(
                    public_image_storage.staging_key(object_key)
                )
            raise ValidationError(
                {"object_key": public_image_storage.finalize_error_message(result)}
            )
        try:
            is_valid_image = public_image_storage.sniff_is_valid_image(object_key)
        except StorageUnavailable:
            return storage_unavailable_response()
        if not is_valid_image:
            public_image_storage.delete_object(object_key)
            public_image_storage.delete_object(public_image_storage.staging_key(object_key))
            raise ValidationError(
                {"object_key": gettext("Uploaded file is not a valid image.")}
            )
        product = lock_related_makerspaces(
            InventoryProduct.objects.select_related('makerspace')
            .filter(pk=product.pk), role="write",
        ).select_for_update(of=('self',)).get()
        if object_key and public_image_storage.public_image_key_in_use(
            product.makerspace_id,
            object_key,
            product_id=product.pk,
        ):
            raise ValidationError({"object_key": gettext("This image is already in use.")})
        old_key = product.image_key
        if object_key != old_key:
            charge_upload(product.makerspace, result.size, object_key=object_key)
        if old_key and old_key != object_key:
            public_image_storage.release_public_image_on_commit(
                product.makerspace, old_key
            )
        product.image_key = object_key
        product.save(update_fields=["image_key", "updated_at"])
        audit.record(
            request.user,
            "inventory.image_attached",
            makerspace=product.makerspace,
            target=product,
        )
        return Response(InventoryProductAdminSerializer(product).data)

    @extend_schema(
        tags=["Admin inventory"],
        summary="Clear an inventory product image",
        request=None,
        responses={
            **errors(401, 403, 404),
            200: InventoryProductAdminSerializer,
        },
    )
    @transaction.atomic
    def delete(self, request, pk, *args, **kwargs):
        product = self._product(request, pk)
        product = lock_related_makerspaces(
            InventoryProduct.objects.select_related('makerspace')
            .filter(pk=product.pk), role="write",
        ).select_for_update(of=('self',)).get()
        old_key = product.image_key
        if old_key:
            public_image_storage.release_public_image_on_commit(
                product.makerspace, old_key
            )
        product.image_key = ""
        product.save(update_fields=["image_key", "updated_at"])
        audit.record(
            request.user,
            "inventory.image_cleared",
            makerspace=product.makerspace,
            target=product,
        )
        return Response(InventoryProductAdminSerializer(product).data)
