"""A signed-in buyer's own shop orders (member area): list, detail, cancel an unpaid one.

Read through `actor_ids_for`, so orders bought from an account later merged into this one
still show (the buyer column stays on the shell, like `Payment.member`). Only spaces whose
`shop` module is on; a space switched off keeps the rows but hides them (#95).
"""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import actor_ids_for
from apps.core.ascii_int import ascii_int

from .models import ShopOrder
from .buyer_history import buyer_returns_prefetch
from .serializers_public import ShopBuyerOrderSerializer, ShopErrorSerializer

TAGS = ["Member shop"]
ERRORS = {code: ShopErrorSerializer for code in (400, 403, 404, 409)}


class ShopBuyerOrderPageSerializer(serializers.Serializer):
    """The `PageNumberPagination` envelope the list actually returns (not a bare array)."""

    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = ShopBuyerOrderSerializer(many=True)


def my_orders(user):
    from django.db.models import OuterRef, Subquery

    from apps.makerspaces.models import Makerspace
    from apps.makerspaces.servability import servable_queryset
    from apps.payments.models import Payment

    spaces = servable_queryset(Makerspace.objects.filter(enabled_modules__contains=["shop"])).values("pk")
    # The payment's status rides along, as on the staff list, so `payment_waived` needs no query per order
    # (line-web-04a-r5 F2).
    payment_status = Payment.objects.filter(makerspace_id=OuterRef("makerspace_id"),
                                            subject_type=Payment.SubjectType.SHOP_ORDER,
                                            subject_id=OuterRef("pk")).values("status")[:1]
    return (ShopOrder.objects.filter(buyer_id__in=actor_ids_for(user), makerspace_id__in=spaces)
            .annotate(payment_status_for_list=Subquery(payment_status))
            .select_related("makerspace", "pickup_event").prefetch_related("lines", buyer_returns_prefetch()))


class MemberShopOrderListView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="List my shop orders",
                   parameters=[OpenApiParameter("makerspace_id", int, OpenApiParameter.QUERY),
                                          OpenApiParameter("page", int, OpenApiParameter.QUERY)],
                   responses={200: ShopBuyerOrderPageSerializer, **ERRORS})
    def get(self, request):
        rows = my_orders(request.user)
        raw_space_id = request.query_params.get("makerspace_id", "")
        if raw_space_id.isdigit():
            space_id = ascii_int(raw_space_id)
            rows = rows.filter(makerspace_id=space_id) if space_id is not None else rows.none()
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows.order_by("-created_at", "-pk"), request)
        return paginator.get_paginated_response(ShopBuyerOrderSerializer(page, many=True).data)


class MemberShopOrderDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, summary="Read one of my shop orders", responses={200: ShopBuyerOrderSerializer, **ERRORS})
    def get(self, request, pk):
        return Response(ShopBuyerOrderSerializer(get_object_or_404(my_orders(request.user), pk=pk)).data)


class MemberShopOrderCancelView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=TAGS, request=None, responses={200: ShopBuyerOrderSerializer, **ERRORS},
                   summary="Cancel my unpaid order (its stock goes back; nothing is charged)")
    def post(self, request, pk):
        from .services_orders import cancel_unpaid
        order = cancel_unpaid(get_object_or_404(my_orders(request.user), pk=pk), actor=request.user)
        return Response(ShopBuyerOrderSerializer(order).data)
