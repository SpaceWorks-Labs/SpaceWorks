"""Account-owned request/direct/self-checkout history without a membership dashboard."""
from django.db.models import Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from apps.accounts.rbac_borrowers import scope_personal_borrowing
from apps.makerspaces.guards import require_feature, require_module
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.platform import feature_enabled
from .member_history_serializers import OwnBorrowingHistorySerializer
from .public_lending import hide_unless_lending
from .models import HardwareRequest, HardwareRequestItem, PublicToolLoan
from .return_models import ReturnEvent
from .view_helpers import ERROR_400, ERROR_401, ERROR_403, ERROR_404
from apps.hardware_requests.constants import ACTIVE_LOAN_STATUSES


class HistoryPeriodSerializer(serializers.Serializer):
    period = serializers.ChoiceField(choices=("all", "current", "history"), default="all")


class MemberBorrowingHistoryView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = OwnBorrowingHistorySerializer
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return HardwareRequest.objects.none()
        if getattr(self.request, "api_client", None) or getattr(self.request.user, "_claim_audit_context", None):
            raise PermissionDenied(gettext("Borrowing history requires your own account session."))
        hide_unless_lending(self.request.user, self.kwargs["makerspace_id"])
        space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=self.kwargs["makerspace_id"])
        query = HistoryPeriodSerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        period = query.validated_data["period"]
        rows = scope_personal_borrowing(self.request.user, HardwareRequest.objects.all(),
                                        makerspace=space, current_only=period == "current")
        if not feature_enabled(space, "loans.enabled") and period == "current":
            open_loans = rows.filter(
                Q(public_tool_loan__makerspace=space, public_tool_loan__status=PublicToolLoan.Status.CHECKED_OUT)
                | Q(public_tool_loan__isnull=True, status__in=ACTIVE_LOAN_STATUSES)
            )
            if open_loans.exists():
                rows = open_loans
            else:
                require_module(space, "request_workflow")
                require_feature(space, "loans.enabled")
        else:
            require_module(space, "request_workflow")
            require_feature(space, "loans.enabled")
        closed = [HardwareRequest.Status.REJECTED, HardwareRequest.Status.RETURNED,
                  HardwareRequest.Status.CLOSED_WITH_ISSUE, HardwareRequest.Status.CANCELLED,
                  HardwareRequest.Status.EXPIRED]
        if period == "current":
            rows = rows.exclude(status__in=closed)
        elif period == "history":
            rows = rows.filter(status__in=closed)
        return rows.select_related("public_tool_loan", "makerspace", "requester").prefetch_related(
            Prefetch("items", queryset=HardwareRequestItem.objects.select_related("product").order_by("id")),
            Prefetch("returnevent_set", queryset=ReturnEvent.objects.filter(makerspace=space).only("id", "request_id", "created_at").order_by("created_at", "id")),
        ).order_by("-created_at", "-id")

    @extend_schema(tags=["Member borrowing"], summary="List my own borrowing requests, handovers and returns",
                   description="Requires a live personal account. Restricted accounts can select current loans only. When lending is off, the current view can still show outstanding loans, including reviewed requests. Results are scoped to the caller and makerspace.",
                   parameters=[OpenApiParameter("period", str, enum=["all", "current", "history"], required=False)],
                   responses={200: OwnBorrowingHistorySerializer(many=True), 400: ERROR_400,
                              401: ERROR_401, 403: ERROR_403, 404: ERROR_404})
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
