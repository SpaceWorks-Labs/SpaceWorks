from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.hardware_requests.models import PublicProblemReport
from apps.hardware_requests.problem_report_workflow import triage_problem_report
from apps.operations.accountability import open_problem_reports_queryset, problem_report_row
from apps.makerspaces.guards import require_feature, require_module
from apps.openapi_errors import errors
from apps.operations.serializers_problem_reports import (
    ProblemReportQueueSerializer,
    ProblemReportResolvedSerializer,
    ProblemReportTriageResponseSerializer,
    ProblemReportTriageSerializer,
)
from apps.operations.views_report_helpers import _makerspace_for_action_or_local_staff


def _require_problem_reporting(makerspace):
    require_module(makerspace, "request_workflow")
    # REQ-06/REQ-09: problem returns stay open after self-checkout is switched off, so an unresolved
    # report (and the stock it quarantines) stays triageable until it is settled.
    if not PublicProblemReport.objects.filter(makerspace=makerspace, resolved_at__isnull=True).exists():
        require_feature(makerspace, "inventory.self_checkout")


def _gate_problem_reports(user, makerspace_id):
    """One refusal order for list, resolve and triage (decisions 448/673): no standing 404; the feature switch's 404
    before any 403; then staff standing without EDIT_INVENTORY is 403 permission_denied."""
    makerspace = _makerspace_for_action_or_local_staff(user, makerspace_id, rbac.Action.EDIT_INVENTORY)
    if not rbac.can(user, rbac.Action.EDIT_INVENTORY, makerspace.id):
        deny_local(user, makerspace.id, before=lambda _id: _require_problem_reporting(makerspace))
    _require_problem_reporting(makerspace)
    return makerspace


class ProblemReportListView(APIView):
    """Open problem reports, readable by whoever may triage them (EDIT_INVENTORY).

    Decision 224(a) moved the accountability page to the people area (MANAGE_MEMBERS), which
    left the Inventory Manager able to triage a report but with nowhere to list them.
    """

    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Analytics"],
        summary="List open public problem reports",
        request=None,
        parameters=[OpenApiParameter("page", int, OpenApiParameter.QUERY,
                                     description="Page number (24 reports per page, oldest first).")],
        responses={200: ProblemReportQueueSerializer, **errors(401, 403, 404)},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _gate_problem_reports(request.user, makerspace_id)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(open_problem_reports_queryset(makerspace.id), request, view=self)
        return paginator.get_paginated_response([problem_report_row(report) for report in page])


class ProblemReportResolveView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Analytics"],
        summary="Resolve a public problem report",
        request=None,
        responses={200: ProblemReportResolvedSerializer, **errors(400, 401, 403, 404)},
    )
    def post(self, request, makerspace_id, pk, *args, **kwargs):
        makerspace = _gate_problem_reports(request.user, makerspace_id)
        report = get_object_or_404(
            PublicProblemReport.objects.filter(makerspace_id=makerspace.id), pk=pk
        )
        triage_problem_report(report, request.user, outcome=PublicProblemReport.Outcome.NO_ISSUE,
                              resolutions=[], note="", idempotent=True)
        return Response({"id": report.id, "resolved": True})


class ProblemReportTriageView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ProblemReportTriageSerializer

    @extend_schema(
        tags=["Analytics"],
        summary="Triage a public problem report",
        description="Liability-producing dispositions queue a private optional reporter/borrower notice and a separate scoped staff notice. Internal no-issue triage remains audit-only; raw notes never enter channel content.",
        request=ProblemReportTriageSerializer,
        responses={200: ProblemReportTriageResponseSerializer, **errors(400, 401, 403, 404, 409)},
    )
    def post(self, request, makerspace_id, pk, *args, **kwargs):
        # The URL binds the tenant (no origin-scope model lookup, 1526), so the gate answers before the object is
        # read: no standing 404, the lending switches, then the 593 403 -- the same for a foreign and a missing pk.
        makerspace = _gate_problem_reports(request.user, makerspace_id)
        report = get_object_or_404(PublicProblemReport.objects.filter(makerspace_id=makerspace.id), pk=pk)
        serializer = ProblemReportTriageSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        resolved = triage_problem_report(
            report, request.user, **serializer.validated_data
        )
        return Response(
            {
                "id": resolved.id,
                "outcome": resolved.outcome,
                "resolved": resolved.resolved_at is not None,
            }
        )
