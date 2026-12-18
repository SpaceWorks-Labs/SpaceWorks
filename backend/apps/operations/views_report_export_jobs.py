import logging
from contextlib import contextmanager
from types import SimpleNamespace

from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.utils import timezone
from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import serializers
from rest_framework.parsers import FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff, IsActiveSuperAdmin
from apps.accounts.pii_presentation import require_pii_access
from apps.audit.services import record
from apps.core.lock_order import lock_makerspaces
from apps.evidence.storage import StorageUnavailable
from apps.managed_hosting.extra_quotas import check_extra_quota
from apps.openapi_errors import errors
from apps.tenant_migration.gate_runtime import tenant_write

from .durable_dispatch import dispatch
from .models_report_exports import ReportExportJob
from .report_delivery_storage import CONTENT_TYPES, open_report_stream
from .report_download_ticket import ReportDownloadAuthentication, ReportDownloadToken, invalid_ticket
from .report_export_authority import aggregate_context, disclosure_signature, require_job_session
from .report_export_jobs import (
    QUOTA, ReportExportConflict, enqueue, estimate_rows, export_context, job_parameters,
)
from .report_request_contract import PREVIEW_PARAMETERS
from .report_render_throttles import ReportRenderThrottle
from .tasks_report_schedules import run_report_export_task
from .views_reports import _report_context_with_sources
from apps.constants import PRIVATE_NO_STORE_HEADERS


logger = logging.getLogger(__name__)
PARAMETERS = [
    *(param for param in PREVIEW_PARAMETERS if param.name != "limit"),
    OpenApiParameter("format", str, enum=["csv", "xlsx", "pdf"]),
    OpenApiParameter("action", str),
    OpenApiParameter("target_type", str),
    OpenApiParameter("target_id", str),
    OpenApiParameter("actor", int),
]


class ReportEstimateSerializer(serializers.Serializer):
    row_count = serializers.IntegerField()
    at_least = serializers.BooleanField()
    background_available = serializers.BooleanField()


class ReportExportJobSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    status = serializers.ChoiceField(choices=["queued", "ready", "failed"])
    failure_code = serializers.CharField()
    format = serializers.CharField(source="parameters.format")
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()


class ReportExportJobListSerializer(serializers.Serializer):
    results = ReportExportJobSerializer(many=True)


class ReportDownloadTicketSerializer(serializers.Serializer):
    ticket = serializers.CharField()


class ReportEstimateThrottle(ReportRenderThrottle):
    scope = "report_estimate"
    rate = "60/hour"


class ReportEstimateView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ReportEstimateThrottle]

    @extend_schema(tags=["Reports"], summary="Estimate data rows before exporting",
                   description="Applies export filters and row permissions. Counts up to 1,000 data rows.",
                   parameters=PARAMETERS, responses={200: ReportEstimateSerializer, **errors(400, 401, 403, 404, 429)})
    def get(self, request, makerspace_id, report_key):
        space, definition = _report_context_with_sources(request, makerspace_id, report_key, for_export=True)
        return Response(estimate_rows(request, definition, space), headers=PRIVATE_NO_STORE_HEADERS)


class AggregateReportEstimateView(APIView):
    permission_classes = [IsActiveSuperAdmin]
    throttle_classes = [ReportEstimateThrottle]

    @extend_schema(tags=["Reports"], summary="Estimate data rows in a deployment report",
                   parameters=PARAMETERS, responses={200: ReportEstimateSerializer, **errors(400, 401, 403, 404, 429)})
    def get(self, request, report_key):
        definition, context = aggregate_context(request, report_key)
        return Response(estimate_rows(request, definition, platform_context=context), headers=PRIVATE_NO_STORE_HEADERS)


def _export_definition(request, makerspace_id, report_key):
    if makerspace_id is None:
        definition, _ = aggregate_context(request, report_key)
        return None, definition
    return _report_context_with_sources(request, makerspace_id, report_key, for_export=True)


class ReportExportJobCreateView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ReportRenderThrottle]

    def get_throttles(self):
        return super().get_throttles() if self.request.method == "POST" else []

    @extend_schema(tags=["Reports"], operation_id="api_v1_admin_makerspace_reports_export_jobs_list",
                   summary="Find pending and completed jobs for these report filters",
                   parameters=PARAMETERS,
                   responses={200: ReportExportJobListSerializer, **errors(400, 401, 403, 404, 409)})
    def get(self, request, report_key, makerspace_id=None):
        space, definition = _export_definition(request, makerspace_id, report_key)
        parameters = job_parameters(request, space, definition)
        jobs = ReportExportJob.objects.filter(
            makerspace=space, requested_by=request.user, report_key=report_key, parameters=parameters,
            expires_at__gt=timezone.now(),
        )
        visible = Q(status="queued")
        if jobs.filter(status="ready").exists():
            visible |= Q(status="ready", disclosure_signature=disclosure_signature(request.user, space, definition))
        recent = jobs.filter(visible).order_by("-created_at")[:5]
        return Response({"results": ReportExportJobSerializer(recent, many=True).data}, headers=PRIVATE_NO_STORE_HEADERS)

    @extend_schema(tags=["Reports"], summary="Queue a report export",
                   request=None, parameters=PARAMETERS,
                   responses={202: ReportExportJobSerializer, **errors(
                       400, 401, 403, 404, 409, 423, 429,
                       e403="report_export_job_scope, pii_access_required, or permission_denied.",
                       e409="report_export_queue_full or report export quota reached.")})
    def post(self, request, report_key, makerspace_id=None):
        space, definition = _export_definition(request, makerspace_id, report_key)
        job = enqueue(request, space, definition)
        def start():
            try:
                dispatch(run_report_export_task, str(job.pk))
            except Exception:
                # The scheduled sweep will pick up the persisted job.
                logger.exception("report_export_dispatch_failed", extra={"job_id": str(job.pk)})
        transaction.on_commit(start, robust=True)
        return Response(ReportExportJobSerializer(job).data, status=202, headers=PRIVATE_NO_STORE_HEADERS)


@extend_schema_view(get=extend_schema(operation_id="api_v1_admin_reports_export_jobs_list"))
class AggregateReportExportJobCreateView(ReportExportJobCreateView):
    permission_classes = [IsActiveSuperAdmin]


def _owned_job(request, makerspace_id, report_key, job_id, *, lock=False, verify_file=True):
    # Use the original filters to recheck the precise subject and action, not query overrides.
    jobs = ReportExportJob.objects.select_for_update() if lock else ReportExportJob.objects
    job = jobs.filter(pk=job_id, makerspace_id=makerspace_id, report_key=report_key,
                      requested_by=request.user, expires_at__gt=timezone.now()).first()
    if job is None:
        raise Http404
    stored = SimpleNamespace(user=request.user, query_params=job.parameters,
                             api_client=getattr(request, "api_client", None),
                             person_credential=getattr(request, "person_credential", None))
    space, definition = _export_definition(stored, makerspace_id, report_key)
    require_job_session(stored)
    export_context(stored, definition, space)
    if space is not None:
        require_pii_access(request.user, space.pk)
    if verify_file and job.status == "ready" and job.disclosure_signature != disclosure_signature(request.user, space, definition):
        raise ReportExportConflict("report_export_scope_changed", gettext("Report access changed. Prepare a fresh export."))
    return space, job


class ReportExportJobDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Reports"], summary="Check an export job's progress",
                   responses={200: ReportExportJobSerializer, **errors(401, 403, 404, 409)})
    def get(self, request, report_key, job_id, makerspace_id=None):
        _, job = _owned_job(request, makerspace_id, report_key, job_id)
        return Response(ReportExportJobSerializer(job).data, headers=PRIVATE_NO_STORE_HEADERS)


class AggregateReportExportJobDetailView(ReportExportJobDetailView):
    permission_classes = [IsActiveSuperAdmin]


@contextmanager
def _ready_job(request, makerspace_id, report_key, job_id):
    # Check ownership and admission before taking a tenant write boundary.
    _owned_job(request, makerspace_id, report_key, job_id, verify_file=False)
    with tenant_write(makerspace_id) if makerspace_id is not None else transaction.atomic():
        lock_makerspaces((makerspace_id,), role="write", serialize=True)
        space, job = _owned_job(request, makerspace_id, report_key, job_id, lock=True)
        if job.status != "ready":
            raise ReportExportConflict("report_export_not_ready", gettext("The export file is not ready."))
        yield space, job


class ReportExportJobTicketView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Reports"], summary="Authorize a one-use browser attachment download",
                   description="Submit the short-lived ticket in a form POST to the download endpoint.",
                   request=None, responses={200: ReportDownloadTicketSerializer, **errors(401, 403, 404, 409, 423)})
    def post(self, request, report_key, job_id, makerspace_id=None):
        token = ReportDownloadToken.for_path(request.auth, request.path.removesuffix("-ticket"))
        with _ready_job(request, makerspace_id, report_key, job_id) as (space, job):
            check_extra_quota(space, QUOTA)
            now = timezone.now().timestamp()
            job.download_tickets = {
                ticket_id: expires_at for ticket_id, expires_at in job.download_tickets.items()
                if expires_at > now
            }
            job.download_tickets[token["jti"]] = token["exp"]
            job.save(update_fields=["download_tickets"])
            record(request.user, "report.export_download_authorized", makerspace=space, target=job,
                   meta={"report_key": report_key})
        return Response({"ticket": str(token)}, headers=PRIVATE_NO_STORE_HEADERS)


class AggregateReportExportJobTicketView(ReportExportJobTicketView):
    permission_classes = [IsActiveSuperAdmin]


DOWNLOAD_RESPONSES = {
    **{(200, content_type): OpenApiTypes.BINARY for content_type in CONTENT_TYPES.values()},
    **errors(401, 403, 404, 409, 423, 503,
             e409="report_export_not_ready, report_export_scope_changed, or report export quota reached."),
}


class ReportExportJobDownloadView(APIView):
    permission_classes = [IsActiveStaff]
    parser_classes = [FormParser]

    def get_authenticators(self):
        # Schema generation builds the DRF request without Django's setup(), so request may be None.
        if getattr(getattr(self, "request", None), "method", None) == "POST":
            return [ReportDownloadAuthentication()]
        return super().get_authenticators()

    @extend_schema(tags=["Reports"], summary="Stream a completed report export", responses=DOWNLOAD_RESPONSES)
    def get(self, request, report_key, job_id, makerspace_id=None):
        return self._download(request, makerspace_id, report_key, job_id)

    @extend_schema(tags=["Reports"], summary="Stream a completed report with a one-use browser ticket", auth=[],
                   description="The form ticket is the credential and is revalidated against the live browser session.",
                   request={"application/x-www-form-urlencoded": ReportDownloadTicketSerializer},
                   responses={**DOWNLOAD_RESPONSES, **errors(400, 401, 415,
                              e401="report_download_ticket_invalid or the authenticated browser session was revoked.")})
    def post(self, request, report_key, job_id, makerspace_id=None):
        if not isinstance(request.auth, ReportDownloadToken):
            raise invalid_ticket()
        return self._download(request, makerspace_id, report_key, job_id, ticket_id=request.auth["jti"])

    def _download(self, request, makerspace_id, report_key, job_id, *, ticket_id=None):
        body = None
        try:
            with _ready_job(request, makerspace_id, report_key, job_id) as (space, job):
                if ticket_id is not None and job.download_tickets.get(ticket_id, 0) <= timezone.now().timestamp():
                    raise invalid_ticket()
                if space is not None:
                    check_extra_quota(space, QUOTA)
                fmt = job.parameters["format"]
                body = open_report_stream(job.object_key)
                if ticket_id is not None:
                    del job.download_tickets[ticket_id]
                    job.save(update_fields=["download_tickets"])
                record(request.user, "report.downloaded", makerspace=space, target=job,
                       meta={"report_key": report_key, "format": fmt, "filters": job.parameters})
        except StorageUnavailable:
            return Response({"code": "storage_unavailable", "detail": gettext("The report file is temporarily unavailable.")},
                            status=503, headers=PRIVATE_NO_STORE_HEADERS)
        except BaseException:
            if body is not None:
                body.close()
            raise
        prefix = "all-makerspaces-" if makerspace_id is None else ""
        response = FileResponse(body, as_attachment=True, filename=f"{prefix}{report_key}.{fmt}", content_type=CONTENT_TYPES[fmt],
                                headers=PRIVATE_NO_STORE_HEADERS)
        response["Content-Length"] = str(job.size_bytes)
        return response


class AggregateReportExportJobDownloadView(ReportExportJobDownloadView):
    permission_classes = [IsActiveSuperAdmin]
