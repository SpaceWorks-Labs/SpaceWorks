from django.utils.translation import gettext
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.lock_order import lock_makerspace
from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.admin_api.serializers_inventory import (
    PublicImageAttachRequestSerializer,
    PublicImageUploadRequestSerializer,
    PublicImageUploadResponseSerializer,
)
from apps.admin_api.serializers_makerspaces import MakerspaceSerializer
from apps.audit import services as audit
from apps.evidence.responses import storage_unavailable_response
from apps.evidence.storage import StorageUnavailable
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.inventory import public_image_storage
from apps.makerspaces.limits import charge_upload
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.servability import servable_queryset


_SCOPE_ERRORS = {
    403: OpenApiResponse(description="The actor lacks manage_makerspace here."),
    404: OpenApiResponse(
        description="Makerspace not found, archived, not active, or outside the actor's scope."
    ),
}


class MakerspaceImageView(APIView):
    permission_classes = [IsActiveStaff]
    image_field = ""
    attach_action = ""
    clear_action = ""

    def _makerspace(self, request, makerspace_id):
        makerspace = get_object_or_404(
            rbac.scope_by_action_or_local_staff(  # 593: require_action below answers 403
                request.user,
                rbac.Action.MANAGE_MAKERSPACE,
                servable_queryset(),
                field="id",
            ),
            pk=makerspace_id,
        )
        require_action(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id)
        require_space_wide(request.user, makerspace.id, rbac.Action.MANAGE_MAKERSPACE)  # decision 2252
        return makerspace

    @extend_schema(
        tags=["Admin makerspaces"],
        summary="Create a makerspace public image upload URL",
        request=PublicImageUploadRequestSerializer,
        responses={
            201: PublicImageUploadResponseSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
            **_SCOPE_ERRORS,
            503: OpenApiResponse(description="Public image storage is unavailable."),
        },
    )
    def post(self, request, makerspace_id, *args, **kwargs):
        makerspace = self._makerspace(request, makerspace_id)
        serializer = PublicImageUploadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        content_type = serializer.validated_data["content_type"]
        ext = public_image_storage.ext_for(
            content_type,
            serializer.validated_data["filename"],
        )
        object_key = public_image_storage.build_object_key(
            "makerspace", makerspace.id, ext
        )
        from apps.makerspaces.limits import check_upload_headroom
        check_upload_headroom(makerspace)  # #234: refuse before the upload when storage is full
        try:
            upload = public_image_storage.presigned_upload(object_key, content_type, **({"exact_bytes": serializer.validated_data.get("size")} if serializer.validated_data.get("size") is not None else {}))
        except StorageUnavailable:
            return storage_unavailable_response()
        return Response(
            PublicImageUploadResponseSerializer(
                {"object_key": object_key, **upload}
            ).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        tags=["Admin makerspaces"],
        summary="Attach an uploaded public image to a makerspace",
        request=PublicImageAttachRequestSerializer,
        responses={
            200: MakerspaceSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            409: OpenApiResponse(ErrorSerializer, description="storage_public_images_bytes_quota_reached."),
            **_SCOPE_ERRORS,
            503: OpenApiResponse(description="Public image storage is unavailable."),
        },
    )
    @transaction.atomic
    def put(self, request, makerspace_id, *args, **kwargs):
        makerspace = self._makerspace(request, makerspace_id)
        serializer = PublicImageAttachRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        object_key = serializer.validated_data["object_key"]
        expected_prefix = f"makerspace/{makerspace.id}/"
        if not object_key.startswith(expected_prefix):
            raise ValidationError(
                {"object_key": gettext("Image object key is outside this makerspace.")}
            )
        if not public_image_storage.is_safe_object_key(object_key):
            raise ValidationError({"object_key": gettext("Invalid image object key.")})
        if object_key and public_image_storage.public_image_key_in_use(
            makerspace.id,
            object_key,
            makerspace_field=self.image_field,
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
            public_image_storage.delete_object(
                public_image_storage.staging_key(object_key)
            )
            raise ValidationError(
                {"object_key": gettext("Uploaded file is not a valid image.")}
            )
        makerspace = lock_makerspace(makerspace.pk, role="write")
        if object_key and public_image_storage.public_image_key_in_use(
            makerspace.id,
            object_key,
            makerspace_field=self.image_field,
        ):
            raise ValidationError({"object_key": gettext("This image is already in use.")})
        old_key = getattr(makerspace, self.image_field)
        if object_key != old_key:
            charge_upload(makerspace, result.size, object_key=object_key)
        if old_key and old_key != object_key:
            public_image_storage.release_public_image_on_commit(makerspace, old_key)
        setattr(makerspace, self.image_field, object_key)
        makerspace.save(update_fields=[self.image_field, "updated_at"])
        audit.record(
            request.user,
            self.attach_action,
            makerspace=makerspace,
            target=makerspace,
        )
        return Response(
            MakerspaceSerializer(makerspace, context={"request": request}).data
        )

    @extend_schema(
        tags=["Admin makerspaces"],
        summary="Clear a makerspace public image",
        request=None,
        responses={200: MakerspaceSerializer, **_SCOPE_ERRORS},
    )
    @transaction.atomic
    def delete(self, request, makerspace_id, *args, **kwargs):
        makerspace = self._makerspace(request, makerspace_id)
        makerspace = lock_makerspace(makerspace.pk, role="write")
        old_key = getattr(makerspace, self.image_field)
        if old_key:
            public_image_storage.release_public_image_on_commit(makerspace, old_key)
        setattr(makerspace, self.image_field, "")
        makerspace.save(update_fields=[self.image_field, "updated_at"])
        audit.record(
            request.user,
            self.clear_action,
            makerspace=makerspace,
            target=makerspace,
        )
        return Response(
            MakerspaceSerializer(makerspace, context={"request": request}).data
        )


class MakerspaceLogoImageView(MakerspaceImageView):
    image_field = "logo_key"
    attach_action = "makerspace.logo_attached"
    clear_action = "makerspace.logo_cleared"


class MakerspaceCoverImageView(MakerspaceImageView):
    image_field = "cover_image_key"
    attach_action = "makerspace.cover_attached"
    clear_action = "makerspace.cover_cleared"
