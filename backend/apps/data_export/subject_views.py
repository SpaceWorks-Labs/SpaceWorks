"""Authenticated owner-only subject export API."""

from django.utils.translation import gettext
from apps.operations.durable_dispatch import dispatch
from apps.constants import PRIVATE_NO_STORE

import logging

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.accounts.schemas_self_service import ACCOUNT_ERRORS as ERRORS
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_feature, require_module
from apps.makerspaces.own_data_access import own_data_membership
from apps.payments.payout_session import require_own_payout_session

from . import storage
from .models import DataExportJob
from .paused_download import refuse_unless_operator_file
from .serializers import DataExportDownloadUrlSerializer
from .subject_services import SUBJECT_EXPORT_DAILY_ATTEMPTS, create_subject_export, own_jobs, signed_download, visible_own_jobs
from .subject_tasks import run_subject_export_task

logger = logging.getLogger(__name__)


class SubjectExportCreateSerializer(serializers.Serializer):
    def run_validation(self, data=serializers.empty):
        # Reject null/scalar roots before DRF's field-level empty-value validation,
        # which otherwise produces a list where Serializer.errors needs a mapping.
        if not isinstance(data, dict) or data:
            raise serializers.ValidationError({
                "non_field_errors": [gettext("Supply an empty object; identity comes from authentication.")],
            })
        return super().run_validation(data)


class SubjectExportSerializer(serializers.ModelSerializer):
    class Meta:
        model = DataExportJob
        fields = ("id", "status", "failure_code", "failure_detail", "expires_at",
                  "created_at", "completed_at", "manifest")
        read_only_fields = fields


class SubjectExportListSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = SubjectExportSerializer(many=True)


class SubjectExportThrottle(SimpleRateThrottle):
    scope = "subject_export"
    rate = f"{SUBJECT_EXPORT_DAILY_ATTEMPTS}/day"

    def get_cache_key(self, request, view):
        if not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}

    def throttle_success(self):
        # Check the cache before creating a job. Charge it only after admission succeeds.
        return True

    def record_creation(self):
        self.history = self.cache.get(self.key, [])
        self.now = self.timer()
        super().throttle_success()


def enqueue(job):
    try:
        dispatch(run_subject_export_task, str(job.pk))
    except Exception:
        # The subject export sweep recovers pending jobs when the broker is down.
        logger.warning("subject_export_enqueue_failed", extra={"job_id": str(job.pk)})


class SubjectExportBaseView(APIView):
    permission_classes = (IsAuthenticated,)

    def makerspace(self, request, makerspace_id, *, creating=False):
        # Decision 2362: restricted, suspended and former members keep the way to their own data.
        membership = own_data_membership(request.user, makerspace_id)
        if membership is None:
            raise Http404
        space = membership.makerspace
        refuse_unless_operator_file(request.user, space, self.kwargs.get("job_id"))  # decision 2365
        require_module(space, "membership")
        require_module(space, "member_accounts")
        # Decision 2125: an export staff prepared stays open to its owner where the space keeps the member's switch off.
        if creating or not own_jobs(request.user, makerspace_id).filter(prepared_by_staff=True).exists():
            require_feature(space, "membership.self_export")
        return space


class SubjectExportListView(SubjectExportBaseView):
    @extend_schema(tags=["Member account"], summary="List the caller's personal exports",
                   request=None, parameters=[OpenApiParameter("page", int, OpenApiParameter.QUERY, description="Page number (24 rows per page).")],
                   responses={200: SubjectExportListSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        space = self.makerspace(request, makerspace_id)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(visible_own_jobs(request.user, space), request, view=self)
        return paginator.get_paginated_response(SubjectExportSerializer(page, many=True).data)

    @extend_schema(tags=["Member account"], summary="Request a personal ZIP/JSON data export",
                   request=SubjectExportCreateSerializer,
                   responses={202: SubjectExportSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        space = self.makerspace(request, makerspace_id, creating=True)
        serializer = SubjectExportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # Run this after authentication, tenant gates and payload validation. Custom
        # lifecycle hooks are forbidden on claim-reachable routes; the service also
        # enforces the daily limit under the tenant lock when the cache is cold.
        throttle = SubjectExportThrottle()
        if not throttle.allow_request(request, self):
            self.throttled(request, throttle.wait())
        job = create_subject_export(request.user, space)
        throttle.record_creation()
        enqueue(job)
        return Response(SubjectExportSerializer(job).data, status=202)


class SubjectExportDetailView(SubjectExportBaseView):
    @extend_schema(tags=["Member account"], summary="Poll the caller's personal export",
                   request=None, responses={200: SubjectExportSerializer, **ERRORS})
    def get(self, request, makerspace_id, job_id):
        space = self.makerspace(request, makerspace_id)
        job = get_object_or_404(visible_own_jobs(request.user, space), pk=job_id)
        return Response(SubjectExportSerializer(job).data)


class SubjectExportDownloadView(SubjectExportBaseView):
    @extend_schema(tags=["Member account"], summary="Sign a short-lived personal export download URL",
                   description="The file holds the person's own payouts. 403 full_session_required for access tokens and "
                               "API clients.",
                   request=None, responses={200: DataExportDownloadUrlSerializer,
                   503: OpenApiResponse(ErrorSerializer, description="Object storage unavailable."), **ERRORS})
    def post(self, request, makerspace_id, job_id):
        require_own_payout_session(request)  # decision 2458: the file lists what the person was paid
        space = self.makerspace(request, makerspace_id)
        job = get_object_or_404(visible_own_jobs(request.user, space), pk=job_id)
        try:
            payload = signed_download(job, request.user)
        except storage.ExportStorageError:
            return Response({"detail": gettext("Export storage is temporarily unavailable."), "code": "storage_unavailable"}, status=503)
        response = Response(DataExportDownloadUrlSerializer(payload).data)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response
