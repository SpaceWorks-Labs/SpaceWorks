from django.utils.translation import gettext
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.audit import areas
from apps.audit.area_scope import makerspaces_for_area
from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests.serializers_timeline import (
    InventoryChainOfCustodyResponseSerializer,
    RequestTimelineResponseSerializer,
)
from apps.hardware_requests.loan_scope import require_loan_in_scope
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.timeline_service import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    build_inventory_chain_of_custody,
    build_request_timeline,
)
from apps.hardware_requests.view_helpers import ACTION_ERROR_RESPONSES
from apps.inventory.models import InventoryProduct

LIMIT_PARAMETER = OpenApiParameter(
    name="limit",
    type=int,
    location=OpenApiParameter.QUERY,
    required=False,
    description=f"Maximum history events to return. Defaults to {DEFAULT_LIMIT}; capped at {MAX_LIMIT}.",
)


class RequestTimelineView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin requests"],
        summary="Read-only immutable timeline for one hardware request",
        description=(
            "Scans, evidence, asset outcomes, accountability, problem reports and related "
            "audit rows (`kind=audit`; metadata is the presentation-catalogue projection), "
            "ordered by (at, kind, source id). Events with an `evidence_id` carry "
            "`evidence_retention` (`null` = no retention-state row, not proof the bytes "
            "exist). No object key or signed URL is ever returned; photo bytes stay behind "
            "the UPLOAD_EVIDENCE-gated evidence endpoint. Staff limited to one unit get 404 for "
            "a direct loan of somebody outside it, and read \"A colleague\" for staff they do not know."
        ),
        parameters=[LIMIT_PARAMETER],
        responses={200: RequestTimelineResponseSerializer, **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, pk, *args, **kwargs):
        _require_any_audit_scope(request.user)
        scoped = _lending_audit_scope(
            request.user,
            HardwareRequest.objects.select_related(
                "requester",
                "accepted_by",
                "assigned_box",
                "issued_by",
                "issue_evidence",
            ),
        )
        hardware_request = get_object_or_404(scoped, pk=pk)
        require_loan_in_scope(request.user, hardware_request, rbac.Action.VIEW_AUDIT)
        data = build_request_timeline(hardware_request, limit=_limit(request), actor=request.user)
        return Response(RequestTimelineResponseSerializer(data).data)


class InventoryChainOfCustodyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="Read-only chain of custody for one inventory item",
        description="Staff limited to one unit read the loans of people in that unit only, "
                    "and \"A colleague\" for staff they do not know.",
        parameters=[LIMIT_PARAMETER],
        responses={200: InventoryChainOfCustodyResponseSerializer, **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, pk, *args, **kwargs):
        _require_any_audit_scope(request.user)
        scoped = _lending_audit_scope(request.user, InventoryProduct.objects.all())
        product = get_object_or_404(scoped, pk=pk)
        data = build_inventory_chain_of_custody(product, limit=_limit(request), actor=request.user)
        return Response(InventoryChainOfCustodyResponseSerializer(data).data)


def _lending_audit_scope(user, queryset):
    """VIEW_AUDIT spaces where the reader also holds the lending area (#219e)."""
    spaces = makerspaces_for_area(user, areas.LENDING)
    return queryset if spaces is rbac.ALL else queryset.filter(makerspace_id__in=spaces)


def _require_any_audit_scope(user):
    if not rbac.makerspaces_for_action(user, rbac.Action.VIEW_AUDIT):
        raise PermissionDenied()


def _limit(request):
    raw = request.query_params.get("limit", DEFAULT_LIMIT)
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"limit": gettext("Limit must be an integer.")}) from exc
    if value < 1:
        raise ValidationError({"limit": gettext("Limit must be at least 1.")})
    return min(value, MAX_LIMIT)
