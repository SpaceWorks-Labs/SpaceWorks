from django.utils.translation import gettext
from apps.operations.durable_dispatch import dispatch
from django.conf import settings
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import status
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.admin_api.permissions import IsActiveStaff, require_action
from apps.data_export import services, storage
from apps.data_export.models import DataExportJob
from apps.data_export.pii_window import require_export_window
from apps.data_export.serializers import (
    DataExportCreateSerializer,
    DataExportDownloadUrlSerializer,
    DataExportJobSerializer,
)
from apps.data_export.tasks import run_data_export_task
from apps.data_export.throttles import DataExportCreateThrottle
from apps.operations import download_slots
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import Makerspace
from apps.payments.payout_session import require_full_session
from apps.constants import PRIVATE_NO_STORE

WINDOW_403 = ("MANAGE_MAKERSPACE is required for the whole space (`unit_scope_forbids`), and a platform superadmin needs an open PII window on this "
              "makerspace (`pii_access_required`).")


def _authorized_makerspace(actor, makerspace_id):
    if settings.DATA_EXPORT_CONCEAL_FORBIDDEN:
        if not rbac.can(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace_id):
            raise NotFound()
    makerspace = get_object_or_404(Makerspace, pk=makerspace_id)
    require_action(actor, rbac.Action.MANAGE_MAKERSPACE, makerspace.pk)
    require_space_wide(actor, makerspace.pk, rbac.Action.MANAGE_MAKERSPACE)  # decision 2240: it holds every unit
    return makerspace


def _is_superadmin(actor):
    return actor.is_superuser or actor.role == actor.Role.SUPERADMIN


def _staff_jobs(actor):
    jobs = rbac.scope_by_action(
        actor, rbac.Action.MANAGE_MAKERSPACE, DataExportJob.objects.all(),
    ).exclude(fidelity="SUBJECT")
    if settings.DATA_EXPORT_CONCEAL_FORBIDDEN and not _is_superadmin(actor):
        return jobs.filter(fidelity="REDACTED")
    return jobs


class DataExportListCreateView(APIView):
    permission_classes = (IsActiveStaff,)

    @extend_schema(
        tags=["Data exports"],
        summary="List makerspace data-export jobs",
        responses={
            200: DataExportJobSerializer(many=True),
            403: OpenApiResponse(description=WINDOW_403),
            404: OpenApiResponse(description="Makerspace not found or concealed."),
        },
    )
    def get(self, request, makerspace_id):
        makerspace = _authorized_makerspace(request.user, makerspace_id)
        require_pii_access(request.user, makerspace.pk)
        jobs = _staff_jobs(request.user).filter(makerspace_id=makerspace_id)
        if not _is_superadmin(request.user):
            jobs = jobs.filter(fidelity="REDACTED")
        jobs = jobs[:20]
        return Response(DataExportJobSerializer(jobs, many=True).data)

    @extend_schema(
        tags=["Data exports"],
        summary="Request a redacted makerspace data export",
        request=DataExportCreateSerializer,
        responses={
            201: DataExportJobSerializer,
            400: OpenApiResponse(description="Invalid fidelity or quota/module policy failure."),
            404: OpenApiResponse(description="Makerspace not found or concealed."),
            403: OpenApiResponse(description=WINDOW_403),
            429: OpenApiResponse(description="Export creation rate limit exceeded."),
            503: inline_serializer(
                name="ExportDispatchUnavailable",
                fields={"detail": serializers.CharField(), "code": serializers.CharField(),
                        "job_id": serializers.UUIDField()},
            ),
        },
    )
    def post(self, request, makerspace_id):
        makerspace = _authorized_makerspace(request.user, makerspace_id)
        serializer = DataExportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        require_export_window(request.user, makerspace, "request")
        job = services.create_export_job(request.user, makerspace)
        try:
            dispatch(run_data_export_task, str(job.pk))
        except Exception:
            detail = gettext("The export worker is unavailable.")
            services._fail_job(job, DataExportJob.FailureCode.INTERNAL_ERROR, detail)
            return Response(
                {"detail": detail, "code": "export_dispatch_unavailable", "job_id": str(job.pk)},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        job.refresh_from_db()
        return Response(DataExportJobSerializer(job).data, status=status.HTTP_201_CREATED)

    def get_throttles(self):
        return [DataExportCreateThrottle()] if self.request.method == "POST" else []


class DataExportDetailView(APIView):
    permission_classes = (IsActiveStaff,)

    @extend_schema(
        tags=["Data exports"],
        summary="Poll a makerspace data-export job",
        responses={
            200: DataExportJobSerializer,
            403: OpenApiResponse(description=WINDOW_403),
            404: OpenApiResponse(description="Export job not found in this makerspace."),
        },
    )
    def get(self, request, makerspace_id, job_id):
        makerspace = _authorized_makerspace(request.user, makerspace_id)
        require_pii_access(request.user, makerspace.pk)
        job = get_object_or_404(
            _staff_jobs(request.user), pk=job_id, makerspace_id=makerspace_id
        )
        if job.fidelity == "PORTABLE" and not _is_superadmin(request.user):
            return Response(
                {"detail": gettext("Source superadmin access is required."), "code": "forbidden"},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(DataExportJobSerializer(job).data)


class DataExportDownloadUrlView(APIView):
    permission_classes = (IsActiveStaff,)

    @extend_schema(
        tags=["Data exports"],
        summary="Issue a short-lived one-use export download URL",
        request=None,
        responses={
            200: DataExportDownloadUrlSerializer,
            400: OpenApiResponse(description="Export is not available."),
            403: OpenApiResponse(description=WINDOW_403 + " PORTABLE additionally requires source superadmin. "
                                 "`full_session_required` outside an interactive browser session: the file states payouts."),
            404: OpenApiResponse(description="Export job not found in this makerspace."),
        },
    )
    def post(self, request, makerspace_id, job_id):
        require_full_session(request)  # decision 2462: the file lists what other people were paid
        makerspace = _authorized_makerspace(request.user, makerspace_id)
        job = get_object_or_404(
            _staff_jobs(request.user), pk=job_id, makerspace_id=makerspace_id
        )
        if job.fidelity == "PORTABLE" and not _is_superadmin(request.user):
            return Response(
                {"detail": gettext("Source superadmin access is required."), "code": "forbidden"},
                status=status.HTTP_403_FORBIDDEN,
            )
        require_export_window(request.user, makerspace, "download_url", job)
        raw, expires_at = services.issue_download_token(job, request.user)
        path = reverse(
            "data-export-download",
            kwargs={"job_id": job.pk, "token": raw},
        )
        payload = {"url": request.build_absolute_uri(path), "expires_at": expires_at}
        return Response(DataExportDownloadUrlSerializer(payload).data)


class DataExportDownloadView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes = ()

    @extend_schema(
        tags=["Data exports"],
        summary="Consume a one-use export download URL",
        auth=[],
        responses={
            (200, "application/zip"): bytes,
            (200, "application/octet-stream"): bytes,
            404: OpenApiResponse(description="Download link is invalid, expired, or used."),
            423: OpenApiResponse(description="The source tenant is frozen."),
            503: OpenApiResponse(description="Archive storage is unavailable."),
        },
    )
    def get(self, request, job_id, token):
        try:
            job, body = services.open_download(job_id, token, download_slots.admit_for(request))
        except services.DownloadTokenError as exc:
            raise NotFound(str(exc)) from exc
        except storage.ExportStorageError:
            return Response(
                {"detail": gettext("The export archive is temporarily unavailable."), "code": "storage_unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        portable = job.fidelity == "PORTABLE"
        suffix = "tenant-migration.tar.age" if portable else "redacted-export.zip"
        content_type = "application/octet-stream" if portable else "application/zip"
        filename = f"spaceworks-{job.makerspace.slug}-{suffix}"
        response = FileResponse(body, content_type=content_type, as_attachment=True, filename=filename)
        if job.accounted_size_bytes:
            response["Content-Length"] = str(job.accounted_size_bytes)
        response["Cache-Control"] = PRIVATE_NO_STORE
        response["X-Content-Type-Options"] = "nosniff"
        response["Referrer-Policy"] = "no-referrer"
        return response
