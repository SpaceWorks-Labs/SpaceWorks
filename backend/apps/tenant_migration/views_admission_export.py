from django.conf import settings
from django.utils.translation import gettext
from apps.operations.durable_dispatch import dispatch
from django.shortcuts import get_object_or_404
from django.urls import reverse
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.audit import services as audit
from apps.data_export import services as export_services
from apps.data_export.models import DataExportJob
from apps.data_export.pii_window import require_export_window
from apps.data_export.serializers import DataExportDownloadUrlSerializer
from apps.makerspaces.models import Makerspace

from . import admission
from .models_protocol import DisclosureClosureApproval
from .organization_links import linked_count
from .preflight import check_server_can_move
from .serializers import (
    ClosureApprovalCreateSerializer,
    ClosureApprovalSerializer,
    MigrationExportCreateSerializer,
    MigrationExportJobSerializer,
    PendingClosureSerializer,
    TypedErrorSerializer,
)
from .services_export_job import create_migration_export_job
from .tasks import run_migration_export_job_task
from .views_common import AUTH_ERRORS, CANNOT_MOVE, CONFLICT, FIELD_ERRORS, NOT_FOUND, protocol_error

PII_REQUIRED = "pii_access_required"
OWN_CODES = (PII_REQUIRED, "recent_reauth_required")  # the console acts on these two refusals


class MigrationAPIView(APIView):
    permission_classes = [IsActiveSuperAdmin]
    throttle_classes = [ScopedRateThrottle]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        makerspace_id = self.kwargs.get("makerspace_id")
        if makerspace_id is not None:
            self.makerspace = get_object_or_404(Makerspace, pk=makerspace_id)

    def get_throttles(self):
        self.throttle_scope = (
            "tenant_migration_read"
            if self.request.method in {"GET", "HEAD"}
            else "tenant_migration_write"
        )
        return super().get_throttles()

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        codes = {
            status.HTTP_400_BAD_REQUEST: "invalid_request",
            status.HTTP_401_UNAUTHORIZED: "not_authenticated",
            status.HTTP_403_FORBIDDEN: "permission_denied",
            status.HTTP_404_NOT_FOUND: "not_found",
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: "unsupported_media_type",
            status.HTTP_429_TOO_MANY_REQUESTS: "throttled",
        }
        if (
            response.status_code in codes
            and isinstance(response.data, dict)
            and "detail" in response.data
        ):
            response.data = {
                "detail": str(response.data["detail"]),
                "code": response.data["code"] if response.data.get("code") in OWN_CODES else codes[response.status_code],
            }
        return response


class DisclosureClosureView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="Compute the pending PORTABLE disclosure closure", responses={200: PendingClosureSerializer, **AUTH_ERRORS})
    def get(self, request, makerspace_id):
        space = self.makerspace
        closure = admission.compute_pending_closure(space)
        audit.record(
            request.user, "tenant_migration.disclosure_computed", makerspace=space,
            target=space, meta={
                "closure_digest": closure["digest"],
                "identity_count": len(closure["identities"]), "format_version": 1,
            },
        )
        closure = {**closure, "organization_linked_records": linked_count(space.pk),
                   "encryption_on": settings.PII_ENCRYPTION_ENABLED}
        return Response(PendingClosureSerializer(
            closure, context={"request": request, "makerspace_id": space.pk}
        ).data)


class DisclosureApprovalListCreateView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="List disclosure approvals", responses={200: ClosureApprovalSerializer(many=True), **AUTH_ERRORS})
    def get(self, request, makerspace_id):
        space = self.makerspace
        rows = DisclosureClosureApproval.objects.filter(makerspace=space).order_by(
            "-approved_at", "-pk"
        )[:20]
        audit.record(
            request.user, "tenant_migration.disclosure_approvals_read",
            makerspace=space, target=space,
            meta={"approval_count": len(rows), "format_version": 1},
        )
        return Response(ClosureApprovalSerializer(rows, many=True).data)

    @extend_schema(tags=["Tenant migration"], summary="Approve each identity in one exact disclosure closure", request=ClosureApprovalCreateSerializer, responses={201: ClosureApprovalSerializer, 400: FIELD_ERRORS, 409: CANNOT_MOVE, **AUTH_ERRORS})
    def post(self, request, makerspace_id):
        space = self.makerspace
        serializer = ClosureApprovalCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Opening the window adds the superadmin to the list (its audit row), so it comes before the approval.
        require_export_window(request.user, space, "move")
        try:
            check_server_can_move(space)  # nobody approves a disclosure for a move that cannot start
            row = admission.approve_closure(
                actor=request.user, makerspace=space, **serializer.validated_data
            )
        except Exception as exc:
            return protocol_error(exc)
        return Response(ClosureApprovalSerializer(row).data, status=status.HTTP_201_CREATED)


class DisclosureApprovalRevokeView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="Revoke a disclosure approval", request=None, responses={200: ClosureApprovalSerializer, 404: NOT_FOUND, **AUTH_ERRORS})
    def post(self, request, makerspace_id, approval_id):
        row = get_object_or_404(
            DisclosureClosureApproval, pk=approval_id, makerspace_id=makerspace_id
        )
        return Response(ClosureApprovalSerializer(
            admission.revoke_approval(actor=request.user, approval=row)
        ).data)


class MigrationExportListCreateView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="List PORTABLE migration export jobs", responses={200: MigrationExportJobSerializer(many=True), **AUTH_ERRORS})
    def get(self, request, makerspace_id):
        space = get_object_or_404(Makerspace, pk=makerspace_id)
        rows = DataExportJob.objects.filter(
            makerspace_id=makerspace_id, fidelity="PORTABLE",
            migration_export__isnull=False,
        ).select_related("migration_export", "makerspace__source_migration_gate")[:20]
        audit.record(
            request.user, "tenant_migration.exports_read", makerspace=space, target=space,
            meta={"export_count": len(rows), "format_version": 1},
        )
        return Response(MigrationExportJobSerializer(rows, many=True).data)

    @extend_schema(tags=["Tenant migration"], summary="Create a target-recipient-encrypted PORTABLE export", request=MigrationExportCreateSerializer, responses={202: MigrationExportJobSerializer, 400: FIELD_ERRORS, 409: CANNOT_MOVE, 503: OpenApiResponse(description="Migration worker unavailable."), **AUTH_ERRORS, 403: OpenApiResponse(response=TypedErrorSerializer, description="Superadmin access and an open PII window on this makerspace (`pii_access_required`) are required.")})
    def post(self, request, makerspace_id):
        serializer = MigrationExportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        space = self.makerspace
        require_export_window(request.user, space, "move")
        approval = get_object_or_404(
            DisclosureClosureApproval,
            pk=serializer.validated_data["approval_id"], makerspace=space,
        )
        try:
            job = create_migration_export_job(
                actor=request.user, makerspace=space, approval=approval,
                target_age_recipient=serializer.validated_data["target_age_recipient"],
            )
        except Exception as exc:
            return protocol_error(exc)
        try:
            dispatch(run_migration_export_job_task, str(job.pk))
        except Exception:
            export_services._fail_job(
                job, DataExportJob.FailureCode.INTERNAL_ERROR,
                gettext("The migration export worker is unavailable."),
            )
            return Response(
                {"detail": gettext("The migration export worker is unavailable."), "code": "worker_unavailable"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        job.refresh_from_db()
        return Response(MigrationExportJobSerializer(job).data, status=status.HTTP_202_ACCEPTED)


class MigrationExportDetailView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="Read a PORTABLE migration export job", responses={200: MigrationExportJobSerializer, 404: NOT_FOUND, **AUTH_ERRORS})
    def get(self, request, makerspace_id, job_id):
        job = get_object_or_404(
            DataExportJob.objects.select_related("migration_export", "makerspace__source_migration_gate"),
            pk=job_id, makerspace_id=makerspace_id, fidelity="PORTABLE",
            migration_export__isnull=False,
        )
        audit.record(
            request.user, "tenant_migration.export_read", makerspace=job.makerspace,
            target=job, meta={"export_id": str(job.pk), "format_version": 1},
        )
        return Response(MigrationExportJobSerializer(job).data)


class MigrationExportDownloadUrlView(MigrationAPIView):
    @extend_schema(tags=["Tenant migration"], summary="Issue the one-use PORTABLE archive download URL", request=None, responses={200: DataExportDownloadUrlSerializer, 400: CONFLICT, 404: NOT_FOUND, **AUTH_ERRORS})
    def post(self, request, makerspace_id, job_id):
        job = get_object_or_404(
            DataExportJob, pk=job_id, makerspace_id=makerspace_id,
            fidelity="PORTABLE", migration_export__isnull=False,
        )
        try:
            raw, expires_at = export_services.issue_download_token(job, request.user)
        except Exception as exc:
            return protocol_error(exc)
        url = request.build_absolute_uri(reverse("data-export-download", args=(job.pk, raw)))
        return Response(DataExportDownloadUrlSerializer({"url": url, "expires_at": expires_at}).data)
