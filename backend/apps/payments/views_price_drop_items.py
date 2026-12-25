"""Money a price drop still owes outside any refund case: list it, mark it settled (2338)."""

from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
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
    403: OpenApiResponse(ErrorSerializer, description="view_finance to read, record_payment to settle, "
                                                     "for the whole space."),
    404: OpenApiResponse(ErrorSerializer, description="Makerspace or open item not found in your scope."),
}


class OpenItemSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    payment_id = serializers.IntegerField()
    label = serializers.CharField(allow_blank=True)
    amount = serializers.CharField()
    currency = serializers.CharField()
    since = serializers.DateTimeField()


class OpenItemKeySerializer(serializers.Serializer):
    registration_id = serializers.IntegerField(min_value=1)
    payment_id = serializers.IntegerField(min_value=1)


def _space(actor, makerspace_id, action):
    """The queue's own concealment first; then finance authority over the whole space."""
    from apps.makerspaces.models import Makerspace

    require_queue(actor, makerspace_id)
    if not rbac.can(actor, action, makerspace_id):
        from rest_framework.exceptions import PermissionDenied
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
                   request=OpenItemKeySerializer, responses={204: None, **ERRORS})
    def post(self, request, makerspace_id):
        space = _space(request.user, makerspace_id, rbac.Action.RECORD_PAYMENT)
        body = OpenItemKeySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        open_items.settle(request.user, space, **body.validated_data)
        return Response(status=204)
