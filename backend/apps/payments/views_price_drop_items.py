"""Money a price drop still owes outside any refund case: list it, mark it settled (2338)."""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.member_unit_scope import require_space_wide_any
from apps.payments.price_drop import open_items
from apps.payments.refund_case_access import require_queue

ERRORS = {
    401: OpenApiResponse(ErrorSerializer, description="Authentication required."),
    403: OpenApiResponse(ErrorSerializer, description="view_finance to read; a finance approver (view_finance "
                                                     "and record_payment) to settle, for the whole space."),
    404: OpenApiResponse(ErrorSerializer, description="Makerspace or open item not found in your scope."),
}


class OpenItemSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    payment_id = serializers.IntegerField()
    label = serializers.CharField(allow_blank=True)
    amount = serializers.CharField()
    currency = serializers.CharField()
    since = serializers.DateTimeField()
    given_back = serializers.CharField(allow_null=True, help_text=(
        "Set when the charge returned money nobody tied to a place; check it before paying."))
    charged = serializers.CharField(help_text="The whole charge the money was taken on.")


class OpenItemKeySerializer(serializers.Serializer):
    registration_id = serializers.IntegerField(min_value=1)
    payment_id = serializers.IntegerField(min_value=1)
    amount = serializers.DecimalField(max_digits=13, decimal_places=3, help_text="The amount the list showed.")


def _approver(actor, makerspace_id):
    """Settling says money went back: the authority that decides a price-drop case (2349)."""
    from apps.makerspaces.models import Makerspace
    from apps.payments.price_drop.approval import is_finance_approver

    require_queue(actor, makerspace_id)
    if not is_finance_approver(actor, makerspace_id):
        raise PermissionDenied()
    for action in (rbac.Action.VIEW_FINANCE, rbac.Action.RECORD_PAYMENT):
        require_space_wide_any(actor, makerspace_id, (action,))
    return Makerspace.objects.get(pk=makerspace_id)


def _space(actor, makerspace_id, action):
    """The queue's own concealment first; then finance authority over the whole space."""
    from apps.makerspaces.models import Makerspace

    require_queue(actor, makerspace_id)
    if not rbac.can(actor, action, makerspace_id):
        raise PermissionDenied()
    require_space_wide_any(actor, makerspace_id, (action,))
    return Makerspace.objects.get(pk=makerspace_id)


class PriceDropOpenItemsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Payments"], summary="Price-drop money no refund case could carry",
                   responses={200: OpenItemSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        _space(request.user, makerspace_id, rbac.Action.VIEW_FINANCE)
        return Response(OpenItemSerializer(open_items.open_items(makerspace_id), many=True).data)


class PriceDropOpenItemSettleView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Payments"], summary="Mark a price-drop open item settled",
                   description="For money dealt with outside the ledger. Audited "
                               "`pricing.price_drop_uncovered_settled`.",
                   request=OpenItemKeySerializer,
                   responses={204: None, 409: OpenApiResponse(ErrorSerializer, description="`open_item_changed`: "
                              "the amount owed is no longer the one sent."), **ERRORS})
    def post(self, request, makerspace_id):
        space = _approver(request.user, makerspace_id)
        body = OpenItemKeySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        open_items.settle(request.user, space, **body.validated_data)
        return Response(status=204)
