from django.utils.translation import gettext
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.backup import services, storage
from apps.backup.services_access import open_download
from apps.operations import download_slots
from apps.backup.release_match import made_with
from apps.backup.models import ARCHIVE_PURGE_WARNING, BackupArchive
from apps.backup.serializers import (
    BackupArchiveCreateSerializer,
    BackupArchiveSerializer,
    BackupDownloadSerializer,
)
from apps.backup.tasks import run_backup_archive_task
from apps.backup.views_common import (
    AUTH_ERRORS, NOT_FOUND, REAUTH_ERRORS, VALIDATION_ERROR, RecentRecoveryReauthentication,
)
from apps.makerspaces.models import Makerspace
from apps.constants import PRIVATE_NO_STORE


class DeploymentArchiveListCreateView(APIView):
    permission_classes = [IsActiveSuperAdmin, RecentRecoveryReauthentication]

    @extend_schema(tags=["Backup"], summary="List full-deployment backup archives and in-progress jobs", responses={200: BackupArchiveSerializer(many=True), **AUTH_ERRORS})
    def get(self, request):
        rows = BackupArchive.objects.filter(
            scope=BackupArchive.Scope.DEPLOYMENT
        )[:30]
        return Response(BackupArchiveSerializer(rows, many=True).data)

    @extend_schema(tags=["Backup"], summary="Request an age-encrypted full-deployment backup", request=BackupArchiveCreateSerializer, responses={202: BackupArchiveSerializer, 409: OpenApiResponse(description="Managed host operation or unqualified writer drain is unavailable."), 503: OpenApiResponse(description="The backup worker is unavailable."), **REAUTH_ERRORS})
    def post(self, request):
        archive = services.create_archive(request.user, scope=BackupArchive.Scope.DEPLOYMENT)
        if not _dispatch(archive):
            return Response(BackupArchiveSerializer(archive).data, status=503)
        return Response(BackupArchiveSerializer(archive).data, status=status.HTTP_202_ACCEPTED)


class MakerspaceArchiveListCreateView(APIView):
    # Superadmin only (owner decision #111 Q2): Space Managers no longer request or
    # download archives; they keep a read-only "Last backup" line instead.
    permission_classes = [IsActiveSuperAdmin, RecentRecoveryReauthentication]

    def _makerspace(self, request, makerspace_id):
        return get_object_or_404(Makerspace, pk=makerspace_id)

    @extend_schema(tags=["Backup"], summary="List makerspace backup archives and in-progress jobs", responses={200: BackupArchiveSerializer(many=True), 404: NOT_FOUND, **AUTH_ERRORS})
    def get(self, request, makerspace_id):
        makerspace = self._makerspace(request, makerspace_id)
        rows = BackupArchive.objects.filter(
            scope=BackupArchive.Scope.MAKERSPACE, makerspace=makerspace
        )[:30]
        return Response(BackupArchiveSerializer(rows, many=True).data)

    @extend_schema(tags=["Backup"], summary="Request an age-encrypted makerspace backup", request=BackupArchiveCreateSerializer, responses={202: BackupArchiveSerializer, 409: OpenApiResponse(description="Managed host operation or unqualified writer drain is unavailable."), 404: NOT_FOUND, 503: OpenApiResponse(description="The backup worker is unavailable."), **REAUTH_ERRORS})
    def post(self, request, makerspace_id):
        makerspace = self._makerspace(request, makerspace_id)
        archive = services.create_archive(
            request.user, scope=BackupArchive.Scope.MAKERSPACE, makerspace=makerspace
        )
        if not _dispatch(archive):
            return Response(BackupArchiveSerializer(archive).data, status=503)
        return Response(BackupArchiveSerializer(archive).data, status=status.HTTP_202_ACCEPTED)


class BackupDownloadUrlView(APIView):
    # Every archive is opened by the platform key, so only the superadmin downloads.
    permission_classes = [IsActiveSuperAdmin, RecentRecoveryReauthentication]

    @extend_schema(tags=["Backup"], summary="Issue a one-use backup download URL", request=None, responses={200: BackupDownloadSerializer, 400: VALIDATION_ERROR, 404: NOT_FOUND, **REAUTH_ERRORS})
    def post(self, request, archive_id):
        archive = get_object_or_404(BackupArchive, pk=archive_id)
        token, expires_at = services.issue_download_token(archive, request.user)
        url = request.build_absolute_uri(reverse("backup-archive-download", args=(archive.pk, token)))
        return Response({"url": url, "expires_at": expires_at, "purge_warning": ARCHIVE_PURGE_WARNING})


class BackupArchiveDownloadView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(tags=["Backup"], summary="Consume a one-use backup download", auth=[], responses={(200, "application/octet-stream"): OpenApiResponse(OpenApiTypes.BINARY, description="Age-encrypted archive stream."), 404: OpenApiResponse(description="Download is invalid, expired or unavailable."), 423: OpenApiResponse(description="The source tenant is frozen."), 503: OpenApiResponse(description="The source gate is unavailable.")})
    def get(self, request, archive_id, token):
        try:
            archive, body = open_download(archive_id, token, download_slots.admit_for(request))
        except (services.DownloadTokenError, storage.BackupStorageError):
            return Response({"detail": gettext("The backup download is unavailable."), "code": "not_found"}, status=404)
        response = StreamingHttpResponse(body.iter_chunks(), content_type="application/octet-stream")
        # The needed release, outside the encrypted file (superadmin-recovery-r2 F4).
        release = made_with(archive.manifest) if archive.scope == BackupArchive.Scope.DEPLOYMENT else ""
        name = "-".join(part for part in ("spaceworks", archive.scope, release, str(archive.id)) if part)
        response["Content-Disposition"] = f'attachment; filename="{name}.tar.age"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = PRIVATE_NO_STORE
        response["Referrer-Policy"] = "no-referrer"
        return response


def _dispatch(archive):
    try:
        run_backup_archive_task.delay(str(archive.pk))
        return True
    except Exception as exc:
        services.fail_archive_dispatch(archive, exc)
        archive.refresh_from_db()
        return False
