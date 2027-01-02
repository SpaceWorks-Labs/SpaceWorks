"""Staff "Declare lost" on an issued loan (decision 2129, persona-fx-lending F3)."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests import workflow
from apps.hardware_requests.handover_views import _ON_LOAN, _require_status, _scoped_action_request
from apps.hardware_requests.lost_workflow import LOST_REASONS, MAX_REMARK
from apps.hardware_requests.serializers import AdminRequestSerializer
from apps.hardware_requests.view_helpers import ACTION_ERROR_RESPONSES


class DeclareLostSerializer(serializers.Serializer):
    reason = serializers.ChoiceField(choices=LOST_REASONS)
    remark = serializers.CharField(max_length=MAX_REMARK)
    item_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1, max_value=9223372036854775807),
        required=False, min_length=1, max_length=200,
        help_text="Loan lines to declare lost; omit for every line still out.",
    )


class DeclareLostView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin requests"],
        summary="Declare issued loan items lost",
        description=("For a tool that will not come back: a reason and a remark, no photo. The outstanding "
                     "quantity becomes lost, a lost accountability row cites the loan's issue photo, and the "
                     "request closes with an issue once nothing is left out. Needs return_request."),
        request=DeclareLostSerializer,
        responses={200: AdminRequestSerializer, **ACTION_ERROR_RESPONSES},
    )
    def post(self, request, pk, *args, **kwargs):
        hardware_request = _scoped_action_request(request, pk, rbac.Action.RETURN_REQUEST)
        _require_status(hardware_request, _ON_LOAN, "declare lost")
        serializer = DeclareLostSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = workflow.declare_lost(
            request.user, hardware_request, reason=serializer.validated_data["reason"],
            remark=serializer.validated_data["remark"], item_ids=serializer.validated_data.get("item_ids"),
        )
        return Response(AdminRequestSerializer(updated, context={"request": request}).data)
