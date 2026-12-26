from django.utils.translation import gettext
import logging

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response

from apps.accounts import rbac
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.accounts.permissions import (
    HasMakerspaceAction,
    StaffAPIView,
)
from apps.accounts.models import User
from apps.admin_api.permissions import gate_local_action
from apps.audit import services as audit
from apps.core.lock_order import lock_makerspaces
from apps.constants import PRIVATE_NO_STORE_HEADERS
from apps.evidence.models import EvidenceObjectRetentionState, EvidencePhoto
from apps.evidence.serializers import (
    EvidenceCleaningResponseSerializer,
    EvidenceGetResponseSerializer,
    EvidenceExpiredResponseSerializer,
    EvidenceUrlRequestSerializer,
    EvidenceUrlResponseSerializer,
)
from apps.evidence.receipt_recovery import staging_may_be_shown
from apps.evidence.responses import storage_unavailable_response, unusable_response
from apps.evidence.services_upload import issue_upload
from apps.evidence.storage import (
    StorageUnavailable,
    object_exists,
    presigned_get_url,
    staging_key,
)
from apps.makerspaces.models import Makerspace
from apps.makerspaces.guards import require_module
from apps.openapi_errors import errors

logger = logging.getLogger(__name__)


class ActiveAuthenticatedPermission(BasePermission):
    def has_permission(self, request, view):
        user = getattr(request, "user", None)
        return bool(
            getattr(user, "is_authenticated", False)
            and user.access_status == User.AccessStatus.ACTIVE
            and not getattr(user, "must_change_password", False)
        )


class EvidenceUploadUrlView(StaffAPIView):
    required_action = rbac.Action.UPLOAD_EVIDENCE
    permission_classes = [IsAuthenticated, HasMakerspaceAction]

    @extend_schema(
        summary="Create an evidence upload URL",
        request=EvidenceUrlRequestSerializer,
        responses={
            201: EvidenceUrlResponseSerializer,
            400: OpenApiResponse(ErrorSerializer, description="Invalid upload; upload_size_required (declare size in bytes on PUT-only storage), upload_limit (file/headroom) or limit_reached (combined storage)."),
            **errors(401, 403, 404, e403="Insufficient makerspace permission."),
            409: OpenApiResponse(ErrorSerializer, description="storage_evidence_bytes_quota_reached."),
            503: OpenApiResponse(ErrorSerializer, description="storage_unavailable."),
        },
    )
    def post(self, request, *args, **kwargs):
        makerspace_id = self.kwargs["makerspace_id"]
        require_module(makerspace_id, "evidence_uploads")
        serializer = EvidenceUrlRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        evidence_type = serializer.validated_data["evidence_type"]
        content_type = serializer.validated_data["content_type"]
        size_bytes = serializer.validated_data.get("size", serializer.validated_data.get("size_bytes"))
        makerspace = get_object_or_404(Makerspace, pk=makerspace_id)
        try:
            _photo, data = issue_upload(
                makerspace,
                actor=request.user,
                evidence_type=evidence_type,
                content_type=content_type,
                size_bytes=size_bytes,
                # The staff presign is one of the two cleanup-eligible creators.
                consumption_state=EvidencePhoto.ConsumptionState.UNCONSUMED,
            )
        except StorageUnavailable:
            logger.warning(
                "evidence_upload_url_storage_unavailable",
                extra={"makerspace_id": makerspace_id, "evidence_type": evidence_type},
                exc_info=True,
            )
            return storage_unavailable_response(gettext("Storage is unavailable."))
        return Response(EvidenceUrlResponseSerializer(data).data, status=201, headers=PRIVATE_NO_STORE_HEADERS)


@extend_schema(summary="Get an evidence photo URL")
class EvidenceDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated, ActiveAuthenticatedPermission]
    # Finance receipts have their own reader (``ReceiptUrlView``, narrowed by finance view):
    # upload rights alone must not open a supplier bill (decision 2209), so here they are a 404.
    queryset = EvidencePhoto.objects.exclude(evidence_type=EvidencePhoto.EvidenceType.RECEIPT)
    serializer_class = EvidenceGetResponseSerializer

    def get_queryset(self):
        return rbac.scope_by_action(self.request.user, rbac.Action.UPLOAD_EVIDENCE, super().get_queryset())

    def get_object(self):
        photo = gate_local_action(
            self.request.user,
            rbac.Action.UPLOAD_EVIDENCE,
            self.filter_queryset(super().get_queryset()),
            pk=self.kwargs["pk"],
            before=lambda space_id: require_module(space_id, "evidence_uploads"),
        )
        self.check_object_permissions(self.request, photo)
        from apps.hardware_requests.loan_scope import require_photo_in_scope
        require_photo_in_scope(self.request.user, photo)  # decision 2301: as the loan it belongs to
        return photo

    @extend_schema(
        responses={
            200: EvidenceGetResponseSerializer,
            **errors(401, 403),
            404: OpenApiResponse(ErrorSerializer, description="Evidence was not found or evidence uploads are disabled."),
            409: OpenApiResponse(
                EvidenceCleaningResponseSerializer,
                description=(
                    "The evidence object is missing (evidence_not_uploaded), an abandoned upload is being "
                    "cleaned (evidence_cleanup_in_progress), or the stored file failed the checks (evidence_unusable)."
                ),
            ),
            410: EvidenceExpiredResponseSerializer,
            503: OpenApiResponse(ErrorSerializer, description="storage_unavailable."),
        },
    )
    def retrieve(self, request, *args, **kwargs):
        photo = self.get_object()
        require_module(photo.makerspace, "evidence_uploads")

        retention_state = EvidenceObjectRetentionState.objects.filter(
            evidence=photo,
            status__in=(
                EvidenceObjectRetentionState.Status.EXPIRED,
                EvidenceObjectRetentionState.Status.CLEANING,
                EvidenceObjectRetentionState.Status.UNUSABLE,
            ),
        ).first()
        if retention_state is not None and retention_state.status == EvidenceObjectRetentionState.Status.UNUSABLE:
            return unusable_response(retention_state.last_error)
        if (
            retention_state is not None
            and retention_state.status == EvidenceObjectRetentionState.Status.CLEANING
        ):
            # Never presign or fall back to staging for an upload being cleaned.
            return Response(
                EvidenceCleaningResponseSerializer(
                    {
                        "code": "evidence_cleanup_in_progress",
                        "detail": gettext("This never-used upload is being cleaned up."),
                    }
                ).data,
                status=status.HTTP_409_CONFLICT,
            )
        if retention_state is not None:
            return Response(
                EvidenceExpiredResponseSerializer(
                    {
                        "code": "evidence_expired",
                        "detail": (
                            gettext("The evidence object expired under the makerspace "
                            "retention policy.")
                        ),
                        "object_expired_at": retention_state.object_expired_at,
                    }
                ).data,
                status=status.HTTP_410_GONE,
            )

        # A presigned upload lands on the staging key and only becomes the final,
        # never-client-writable object when a workflow promotes it. So an uploaded but
        # not-yet-consumed photo lives in staging, and a read that only ever HEADs the
        # final key would report it as never uploaded.
        try:
            readable_key = None
            if object_exists(photo.object_key):
                readable_key = photo.object_key
            elif object_exists(staging_key(photo.object_key)):
                if not staging_may_be_shown(photo):
                    return unusable_response("not_accepted")
                readable_key = staging_key(photo.object_key)
        except StorageUnavailable:
            logger.warning(
                "evidence_head_storage_unavailable",
                extra={"evidence_id": photo.pk, "makerspace_id": photo.makerspace_id},
                exc_info=True,
            )
            return storage_unavailable_response(gettext("Storage is unavailable."))
        if readable_key is None:
            return Response(
                {
                    "code": "evidence_not_uploaded",
                    "detail": gettext("Evidence has not been uploaded."),
                },
                status=status.HTTP_409_CONFLICT,
            )

        try:
            url = presigned_get_url(readable_key)
        except StorageUnavailable:
            logger.warning(
                "evidence_get_url_storage_unavailable",
                extra={"evidence_id": photo.pk, "makerspace_id": photo.makerspace_id},
                exc_info=True,
            )
            return storage_unavailable_response(gettext("Storage is unavailable."))

        with transaction.atomic():
            lock_makerspaces((photo.makerspace_id,), role="write")
            audit.record(request.user, "evidence.viewed", makerspace=photo.makerspace, target=photo)
        return Response(
            EvidenceGetResponseSerializer(
                {"url": url, "expires_in": settings.EVIDENCE_URL_TTL_SECONDS}
            ).data,
            headers=PRIVATE_NO_STORE_HEADERS,
        )
