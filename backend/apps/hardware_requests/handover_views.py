from django.http import Http404
from django.utils.translation import gettext, gettext_noop
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.hardware_requests.issue_block_reasons import ISSUE_BLOCK_REASONS
from apps.hardware_requests.issue_blocks import issue_blocked_reason
from apps.hardware_requests.lending_privacy import private_refusals
from apps.hardware_requests import workflow
from apps.hardware_requests.direct_loan_return_details import return_already_recorded
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.workflow_errors import InvalidTransition
from apps.hardware_requests.serializers import (
    AdminRequestSerializer,
    AssignBoxSerializer,
    IssueRequestSerializer,
    ReturnDueSerializer,
    ReturnRequestSerializer,
)
from apps.hardware_requests.submission_idempotency import RETURN_IDEMPOTENCY_HEADER
from apps.hardware_requests.view_helpers import (
    ACTION_ERROR_RESPONSES,
    ERROR_503,
    handover_surface_module,
    request_queryset,
)
from apps.makerspaces.guards import require_module
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


class AssignBoxView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin requests"],
        summary="Assign box to accepted request",
        request=AssignBoxSerializer,
        responses={200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES,
                   409: OpenApiResponse(ErrorSerializer, description="box_unavailable or invalid_transition.")},
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_action_request(
            request,
            pk,
            rbac.Action.ASSIGN_BOX,
        )
        serializer = AssignBoxSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = workflow.assign_box(
            request.user,
            hardware_request,
            serializer.validated_data["box_code"],
        )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)


class IssueRequestView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin requests"],
        summary="Whether this accepted request can be issued now, and if not why",
        responses={200: inline_serializer("IssueReadiness", {
            "issue_blocked_reason": serializers.ChoiceField(choices=ISSUE_BLOCK_REASONS, allow_blank=True)}),
            **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, pk, *args, **kwargs):
        """Asked when staff open the issue panel, never per list row; the issue call checks everything again."""
        hardware_request = _scoped_action_request(request, pk, rbac.Action.ISSUE_REQUEST)
        return Response({"issue_blocked_reason": issue_blocked_reason(hardware_request, request.user)})

    @extend_schema(
        tags=["Admin requests"],
        summary="Issue accepted request",
        request=IssueRequestSerializer,
        responses={
            200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES, 503: ERROR_503,
            400: OpenApiResponse(ErrorSerializer, description="Invalid scans or quantities, nothing_to_issue, short_reason_required, or invalid_issue_quantity."),
            403: OpenApiResponse(ErrorSerializer, description="Permission denied or requester_blocked."),
            409: OpenApiResponse(ErrorSerializer, description="Workflow conflict, including box_unavailable for a changed, inactive, or revoked box."),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_action_request(
            request,
            pk,
            rbac.Action.ISSUE_REQUEST,
        )
        serializer = IssueRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with private_refusals(request.user, hardware_request.makerspace_id, hardware_request.requester_id):
            updated = workflow.issue_request(
                request.user,
                hardware_request,
                serializer.validated_data["evidence_id"],
                serializer.validated_data["remark"],
                asset_qr_payloads=serializer.validated_data["asset_qr_payloads"],
                rejects=serializer.validated_data["rejects"],
                kit_checklist=serializer.validated_data["kit_checklist"],
                issue_quantities=serializer.validated_data.get("issue_quantities"),
                short_reason=serializer.validated_data.get("short_reason", ""),
                expected_box_id=serializer.validated_data.get("expected_box_id"),
            )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)


class ReturnRequestView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin requests"],
        summary="Return issued request items",
        request=ReturnRequestSerializer, parameters=[RETURN_IDEMPOTENCY_HEADER],
        responses={200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES, 503: ERROR_503},
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_action_request(
            request,
            pk,
            rbac.Action.RETURN_REQUEST,
        )
        # Sent again after a lost answer: the first one may have closed the loan, and it is answered as recorded (2282).
        key = request.headers.get("Idempotency-Key", "")
        if not return_already_recorded(hardware_request, request.user, key):
            _require_status(hardware_request, _ON_LOAN, "return")
        serializer = ReturnRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = workflow.return_items(
            request.user,
            hardware_request,
            serializer.validated_data["evidence_id"],
            serializer.validated_data["remark"],
            serializer.validated_data["box_code"],
            serializer.validated_data["resolutions"],
            capture_source=serializer.validated_data["capture_source"], operation_key=key,
            kit_checklist=serializer.validated_data["kit_checklist"],
            seen_outstanding=serializer.validated_data.get("seen_outstanding"),
        )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)


class SetReturnDueView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin requests"],
        summary="Set request return due time",
        description="A changed effective deadline updates the linked direct loan, resets reminder eligibility and sends one optional borrower notice with old/new local times. An unchanged effective deadline is a no-op.",
        request=ReturnDueSerializer,
        responses={200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES},
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_action_request(
            request,
            pk,
            rbac.Action.ACCEPT_REQUEST,
        )
        serializer = ReturnDueSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = workflow.set_return_due(
            request.user,
            hardware_request,
            serializer.validated_data["return_due_at"],
        )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)


_ON_LOAN = set(ACTIVE_LOAN_STATUSES)
_WRONG_STATE = {
    "return": gettext_noop("Cannot return hardware request with status {status}."),
    "declare lost": gettext_noop("Cannot declare lost hardware request with status {status}."),
}


def _require_status(hardware_request, allowed, verb):
    """State first (decision 1139): a request that cannot take this command is a 409 invalid_transition before its
    payload is validated, so staff never see a misleading field error (e.g. about quantities) for the wrong state."""
    if hardware_request.status not in allowed:
        raise InvalidTransition(gettext(_WRONG_STATE[verb]).format(
            status=gettext(hardware_request.get_status_display()).lower()))


def _scoped_action_request(request, pk, action):
    """Scope by RBAC action, then gate on the module that owns THIS URL surface.

    The action is the authority; the module is only the surface. Keying the module on the
    action instead made `guest_handover` -- an optional module -- refuse `assign_box`,
    `issue` and `return` for every actor including a full Space Manager, so a core-only
    install could accept a request and then never fulfil it.
    """
    module = handover_surface_module(request)
    scoped = rbac.scope_by_action(request.user, action, request_queryset())
    hardware_request = scoped.filter(pk=pk).first()
    if hardware_request is None:
        # The fallback can only select a refusal (593). Keep the action-scoped lookup for admission.
        space_id = HardwareRequest.objects.filter(pk=pk).values_list("makerspace_id", flat=True).first()
        if space_id is not None and not rbac.can(request.user, action, space_id):
            deny_local(request.user, space_id, before=lambda space: require_module(space, module))
        raise Http404
    require_module(hardware_request.makerspace, module)
    return hardware_request
