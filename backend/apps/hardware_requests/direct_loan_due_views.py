"""What the desk reads before it confirms a handout: when the loan will be due (persona-fx-borrowers F2)."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.hardware_requests.direct_loan_due import handout_due, planned_products
from apps.hardware_requests.direct_loan_views import _borrower_for_makerspace, _makerspace_for_action, _require
from apps.hardware_requests.guest_lending import borrowing_pass
from apps.hardware_requests.permissions import CanIssueDirectLoan
from apps.hardware_requests.view_helpers import ACTION_ERROR_RESPONSES
from apps.makerspaces.guards import require_feature
from apps.makerspaces.guest_pass_queries import pass_entitlements

_ID = {"min_value": 1, "max_value": 9223372036854775807}


class DirectLoanDueQuerySerializer(serializers.Serializer):
    borrower_id = serializers.IntegerField(**_ID)
    product_id = serializers.ListField(child=serializers.IntegerField(**_ID), required=False, default=list, max_length=70)
    asset_id = serializers.ListField(child=serializers.IntegerField(**_ID), required=False, default=list, max_length=70)
    box_id = serializers.ListField(child=serializers.IntegerField(**_ID), required=False, default=list, max_length=10)


class DirectLoanDueSerializer(serializers.Serializer):
    due_at = serializers.DateTimeField(help_text="When a handout confirmed now is due, unless staff type another time.")
    on_site_only = serializers.BooleanField(
        help_text="True for a guest pass that covers using items on site only: the loan ends with the visit.")


class DirectLoanDueView(APIView):
    permission_classes = [CanIssueDirectLoan]

    @extend_schema(
        tags=["Admin requests"], summary="When a direct handout would be due",
        description="Reads the due time a handout to this borrower gets from the loan period of the given products, units "
                    "and boxes, the opening hours and the borrower's guest pass. Nothing is stored. Ids of another space "
                    "are ignored. Needs issue_direct_loan; a person who may not borrow here is 403.",
        parameters=[DirectLoanDueQuerySerializer], responses={200: DirectLoanDueSerializer, **ACTION_ERROR_RESPONSES},
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        makerspace = _makerspace_for_action(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace_id)
        require_feature(makerspace, "inventory.self_checkout")
        _require(request.user, rbac.Action.ISSUE_DIRECT_LOAN, makerspace.id)
        query = DirectLoanDueQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        data = query.validated_data
        borrower = _borrower_for_makerspace(makerspace, data["borrower_id"], request.user)
        guest_pass = borrowing_pass(makerspace, borrower)
        return Response(DirectLoanDueSerializer({
            "due_at": handout_due(makerspace, borrower, planned_products(
                makerspace, product_ids=data["product_id"], asset_ids=data["asset_id"], box_ids=data["box_id"])),
            "on_site_only": bool(guest_pass and pass_entitlements(guest_pass).on_site_only),
        }).data)
