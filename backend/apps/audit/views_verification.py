"""Staff API for asynchronous, tenant-scoped audit verification runs.

POST always answers 202 (new or deduplicated run) or a bounded refusal; the work runs in
Celery. A run counts every row of the space and shows the filters others used, so all three
routes need a reader of the whole space (``member_scope.reads_whole_space``). Every route resolves the makerspace through ``scope_by_action(VIEW_AUDIT)`` with
archived spaces excluded, so an out-of-scope space is a 404, never a hint that it exists.
"""

from collections.abc import Mapping

from django.http import Http404
from django.utils.translation import gettext
from drf_spectacular.utils import (
    OpenApiParameter, OpenApiResponse, PolymorphicProxySerializer, extend_schema, inline_serializer,
)
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.audit import verification_runs as runs
from apps.audit.member_scope import reads_whole_space
from apps.audit.models import AuditVerificationRun
from apps.audit.serializers_verification import (
    VerificationAcceptedSerializer,
    VerificationRequestSerializer,
    VerificationRunPageSerializer,
    VerificationRunSerializer,
    run_payload,
    status_url,
)
from apps.makerspaces.models import Makerspace
from apps.payments.payout_session import full_session, require_full_session

ERROR_BODY = inline_serializer(
    "AuditVerificationError", {"code": serializers.CharField(), "detail": serializers.CharField()}
)
DETAIL_ERROR = inline_serializer("AuditVerificationDetailError", {"detail": serializers.CharField()})
FILTER_ERROR = inline_serializer("AuditVerificationFilterError", {
    name: serializers.ListField(child=serializers.CharField(), required=False)
    for name in ("action", "target_type", "target_id", "actor", "start", "end", "non_field_errors")
})
ERRORS = {
    400: OpenApiResponse(PolymorphicProxySerializer(
        component_name="AuditVerificationBadRequest", serializers=[ERROR_BODY, FILTER_ERROR],
        resource_type_field_name=None,
    ), description="Invalid filters, `narrow_audit_range` or `audit_verification_scope_too_large`."),
    401: OpenApiResponse(DETAIL_ERROR, description="Not authenticated."),
    403: OpenApiResponse(DETAIL_ERROR, description="Not active staff, or a reader of only part of the space's audit log."),
    404: OpenApiResponse(DETAIL_ERROR, description="Makerspace or run not in the caller's VIEW_AUDIT scope."),
}


class VerificationPagination(PageNumberPagination):
    page_size = 24


def _scoped_makerspace(user, makerspace_id):
    # 593: local staff without VIEW_AUDIT get 403; no-standing actors keep 404.
    gate_local_action(user, rbac.Action.VIEW_AUDIT, Makerspace.objects.all(), field="id", pk=makerspace_id)
    spaces = rbac.scope_by_action(
        user, rbac.Action.VIEW_AUDIT, Makerspace.objects.all(), field="id"
    )
    archived = rbac.archived_makerspace_ids()
    if archived:
        spaces = spaces.exclude(id__in=archived)
    makerspace = spaces.filter(pk=makerspace_id).first()
    if makerspace is None:
        raise Http404
    if not reads_whole_space(user, makerspace.pk):
        raise PermissionDenied(gettext(
            "Checking the audit log covers the whole space. Your role reads only a part of it."))
    return makerspace


def _payload(request, run):
    event = runs.latest_event(run)
    return run_payload(run, event, superuser=bool(request.user.is_superuser), names=full_session(request))


class AuditVerificationListCreateView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_scope = "audit_verification"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.request.method == "POST" else []

    @extend_schema(
        tags=["Audit verification"],
        summary="List audit verification runs for one makerspace",
        parameters=[OpenApiParameter("page", int, description="Page number (24 runs per page).")],
        responses={200: VerificationRunPageSerializer, **ERRORS},
    )
    def get(self, request, makerspace_id):
        makerspace = _scoped_makerspace(request.user, makerspace_id)
        paginator = VerificationPagination()
        page = paginator.paginate_queryset(
            AuditVerificationRun.objects.filter(makerspace=makerspace).order_by("-pk"),
            request,
            view=self,
        )
        return paginator.get_paginated_response([_payload(request, run) for run in page])

    @extend_schema(
        tags=["Audit verification"],
        summary="Request asynchronous verification of the filtered audit rows",
        description=(
            "Always asynchronous: 202 with the new or deduplicated run (`deduplicated`), "
            "then poll `status_url`. One active run per makerspace (409 "
            "`audit_verification_busy`); at most 10,000 selected rows and bounded expanded "
            "work (400); throttled per user (429). Filters by `actor` or `target_id` need a "
            "browser session."
        ),
        request=VerificationRequestSerializer,
        responses={
            202: VerificationAcceptedSerializer,
            409: OpenApiResponse(ERROR_BODY, description="`audit_verification_busy`."),
            429: OpenApiResponse(DETAIL_ERROR, description="Throttled."),
            **ERRORS,
        },
    )
    def post(self, request, makerspace_id):
        if isinstance(request.data, Mapping) and any(request.data.get(name) not in (None, "") for name in ("actor", "target_id")):
            # Decision 2474: the number of checked rows would tell who did what the audit list does not name here.
            # Asked before the makerspace is looked up (2478).
            require_full_session(request, gettext("The entries of one person or one target can only be checked in the browser."))
        makerspace = _scoped_makerspace(request.user, makerspace_id)
        filters = VerificationRequestSerializer(data=request.data)
        filters.is_valid(raise_exception=True)
        try:
            run, deduplicated = runs.request_run(
                request.user, makerspace.pk, filters.validated_data
            )
        except runs.VerificationRefused as exc:
            return Response({"code": exc.code, "detail": str(exc)}, status=exc.status_code)
        body = {
            "id": run.pk,
            "state": runs.latest_event(run).state,
            "deduplicated": deduplicated,
            "status_url": status_url(run),
        }
        return Response(body, status=status.HTTP_202_ACCEPTED)


class AuditVerificationDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Audit verification"],
        summary="Read one audit verification run's latest state and coverage",
        responses={200: VerificationRunSerializer, **ERRORS},
    )
    def get(self, request, makerspace_id, run_id):
        makerspace = _scoped_makerspace(request.user, makerspace_id)
        run = AuditVerificationRun.objects.filter(makerspace=makerspace, pk=run_id).first()
        if run is None:
            raise Http404
        return Response(_payload(request, run))
