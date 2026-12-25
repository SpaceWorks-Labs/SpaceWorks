"""Staff orders: list and detail (`VIEW_SHOP`), the desk's ready/collect/take-payment
(`SELL_SHOP`), cancelling, returns (`MANAGE_SHOP`, `shop.returns`) and receipts.

No route here moves money by itself: a return or a cancelled paid order opens a refund
case that staff approve in the refund queue (#59).
"""

from django.db.models import Count, OuterRef, Q, Subquery
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.integrations.mail_throttles import MailResendThrottle
from apps.accounts import rbac
from apps.accounts.pii_presentation import mask_data, pii_visible
from apps.admin_api.permissions import IsActiveStaff
from apps.core.ascii_int import ascii_int
from apps.payments.models import Payment

from .gates import MANAGE, SELL, VIEW, object_space, require_feature, staff_space
from .models import ShopOrder
from .serializers_public import ShopErrorSerializer
from .serializers_staff import (
    ShopCancelSerializer, ShopCollectSerializer, ShopDeskPaymentSerializer, ShopReceiptDeliverySerializer,
    ShopReceiptEmailSerializer, ShopReceiptSerializer,
    ShopReturnSerializer, ShopStaffOrderPageSerializer, ShopStaffOrderSerializer,
)
from .unit_scope import require_order_in_unit
from .views_staff_catalogue import PAGE, page
from django.utils.translation import gettext

TAGS = ["Admin shop"]
ERRORS = {code: ShopErrorSerializer for code in (400, 403, 404, 409)}
FILTERS = [*PAGE, OpenApiParameter("status", str, OpenApiParameter.QUERY),
           OpenApiParameter("channel", str, OpenApiParameter.QUERY),
           OpenApiParameter("code", str, OpenApiParameter.QUERY),
           # Decision 242 (SH2): buyer account and product filters.
           OpenApiParameter("buyer", int, OpenApiParameter.QUERY), OpenApiParameter("product", int, OpenApiParameter.QUERY),
           # DEEP-UX-4: order number, or the signed-in buyer's name, username or email.
           OpenApiParameter("q", str, OpenApiParameter.QUERY)]


def order_for(request, pk, action=VIEW):
    order = get_object_or_404(ShopOrder.objects.select_related("makerspace", "buyer", "pickup_event"), pk=pk)
    object_space(request.user, order.makerspace_id, action, "ShopOrder")
    return order


def _out(request, order):
    order = ShopOrder.objects.select_related("makerspace", "buyer", "pickup_event").prefetch_related("lines", "returns").get(
        pk=order.pk)
    return Response(ShopStaffOrderSerializer(order, context={"request": request}).data)


class ShopOrderListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="List shop orders", parameters=FILTERS,
                   responses={200: ShopStaffOrderPageSerializer, **ERRORS},
                   description="Paged queue. `status_counts` counts every status under the OTHER filters, so the "
                               "desk's status tabs show how many orders each queue holds.")
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, VIEW)
        rows = ShopOrder.objects.filter(makerspace=space).select_related("makerspace", "buyer", "pickup_event").prefetch_related(
            "lines", "returns")
        query = request.query_params
        if query.get("channel") in ShopOrder.Channel.values:
            rows = rows.filter(channel=query["channel"])
        if query.get("code"):
            rows = rows.filter(pickup_code=query["code"].strip().upper()[:12])
        if (buyer := ascii_int(query.get("buyer"))) is not None:
            rows = rows.filter(buyer_id=buyer)
        if (product := ascii_int(query.get("product"))) is not None:
            rows = rows.filter(lines__variant__product_id=product).distinct()
        if term := str(query.get("q", "")).strip()[:80]:
            # Guest names are encrypted at rest, so only the signed-in buyer is searchable.
            match = (Q(buyer__first_name__icontains=term) | Q(buyer__last_name__icontains=term)
                     | Q(buyer__username__icontains=term))
            # An email match is an existence oracle for a viewer who may not see emails (manage_members).
            if rbac.can(request.user, rbac.Action.MANAGE_MEMBERS, space.pk):
                match |= Q(buyer__email__icontains=term)
            if (number := ascii_int(term.lstrip("#"))) is not None:
                match |= Q(pk=number)
            rows = rows.filter(match).distinct()
        counts = {row["status"]: row["n"] for row in rows.order_by().values("status").annotate(n=Count("id", distinct=True))}
        if query.get("status") in ShopOrder.Status.values:
            rows = rows.filter(status=query["status"])
        payment_status = Payment.objects.filter(makerspace_id=OuterRef("makerspace_id"),
                                                subject_type=Payment.SubjectType.SHOP_ORDER,
                                                subject_id=OuterRef("pk")).values("status")[:1]
        rows = rows.annotate(payment_status_for_list=Subquery(payment_status))
        response = page(request, rows, ShopStaffOrderSerializer)
        response.data["status_counts"] = {value: counts.get(value, 0) for value in ShopOrder.Status.values}
        return response


class ShopOrderDetailView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Read a shop order", responses={200: ShopStaffOrderSerializer, **ERRORS})
    def get(self, request, pk):
        return _out(request, order_for(request, pk))


class ShopOrderReadyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=None, responses={200: ShopStaffOrderSerializer, **ERRORS},
                   summary="Put a paid order on the pickup shelf (the buyer is told)")
    def post(self, request, pk):
        from .services_orders import mark_ready
        return _out(request, mark_ready(order_for(request, pk, SELL), actor=request.user))


class ShopOrderMovePickupView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=None, responses={200: ShopStaffOrderSerializer, **ERRORS},
                   auth=[{"jwtAuth": []}], summary="Move unavailable event pickup to the makerspace",
                   description="A linked event-to-shop write: requires a staff session, never a bearer token.")
    def post(self, request, pk):
        from .services_orders import move_event_pickup_to_space
        # Decision 216 item 18: linked mutations are session-only.
        if getattr(request, "api_client", None) or getattr(request, "person_credential", None):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied(gettext("This endpoint requires a staff session."))
        return _out(request, move_event_pickup_to_space(order_for(request, pk, SELL), actor=request.user))


class ShopOrderCollectView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=ShopCollectSerializer, responses={200: ShopStaffOrderSerializer, **ERRORS},
                   summary="Hand a paid order over against its pickup code",
                   description="Refused with code `pickup_interrupted` while an event pickup is moved or cancelled "
                               "and not yet moved to the space.")
    def post(self, request, pk):
        from .services_orders import collect
        body = ShopCollectSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        return _out(request, collect(order_for(request, pk, SELL), actor=request.user,
                                     code=body.validated_data["pickup_code"]))


class ShopOrderTakePaymentView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=ShopDeskPaymentSerializer, responses={200: ShopStaffOrderSerializer, **ERRORS,
                       409: OpenApiResponse(ShopErrorSerializer, description="Payment conflict, including `cash_session_currency_mismatch`.")},
                   summary="Take payment at the desk for a pay-at-desk order (cash, UPI or card)",
                   description="Contact details are left empty when `buyer_outside_unit` is true.")
    def post(self, request, pk):
        from .services_pos import collect_payment
        body = ShopDeskPaymentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        order = collect_payment(order_for(request, pk, SELL), actor=request.user, **body.validated_data)
        response = _out(request, order)
        if response.data["buyer_outside_unit"]:  # taking money needs no way to reach the buyer (2304)
            response.data.update(buyer_email="", guest_email="")
        return response


class ShopOrderCancelView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=ShopCancelSerializer, responses={200: ShopStaffOrderSerializer, **ERRORS},
                   summary="Cancel an unpaid order, or (shop managers) a paid order never collected",
                   description="404 for staff limited to one unit when `buyer_outside_unit` is true.")
    def post(self, request, pk):
        from .services_orders import cancel_uncollected, cancel_unpaid
        body = ShopCancelSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        order = order_for(request, pk, SELL)
        if order.status in ShopOrder.OPEN_STATUSES:
            require_order_in_unit(request.user, order, SELL)
            return _out(request, cancel_unpaid(order, actor=request.user, reason="staff"))
        order = order_for(request, pk, MANAGE)
        require_order_in_unit(request.user, order, MANAGE)
        return _out(request, cancel_uncollected(order, actor=request.user, reason=body.validated_data["reason"]))


class ShopOrderReturnView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=ShopReturnSerializer,
                   parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER)], responses={200: ShopStaffOrderSerializer, **ERRORS},
                   summary="Take items back (restock or write off) and open the refund case",
                   description="404 for staff limited to one unit when `buyer_outside_unit` is true.")
    def post(self, request, pk):
        from .services_returns import record_return
        order = order_for(request, pk, MANAGE)
        require_order_in_unit(request.user, order, MANAGE)
        require_feature(order.makerspace, "shop.returns")
        body = ShopReturnSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        record_return(order, actor=request.user, rows=body.validated_data["rows"],
                      reason=body.validated_data["reason"], idempotency_key=request.headers.get("Idempotency-Key", ""))
        return _out(request, order)


class ShopOrderReceiptView(APIView):
    permission_classes = [IsActiveStaff]

    def get_throttles(self):
        extra = [MailResendThrottle()] if self.request.method == "POST" else []  # printing is not limited
        return [*super().get_throttles(), *extra]

    @extend_schema(tags=TAGS, responses={200: ShopReceiptSerializer, **ERRORS},
                   summary="The receipt or tax invoice, itemised for 80 mm and A4 printing")
    def get(self, request, pk):
        from .receipts import receipt_payload
        order = order_for(request, pk, VIEW)
        require_feature(order.makerspace, "shop.receipts")
        payload = receipt_payload(order)
        if not pii_visible(request.user, order.makerspace_id):
            mask_data(payload, ("buyer_name",))
        return Response(ShopReceiptSerializer(payload).data)

    @extend_schema(tags=TAGS, request=ShopReceiptEmailSerializer,
                   responses={200: ShopReceiptDeliverySerializer, **ERRORS},
                   summary="Email the receipt to the buyer and say whether it was sent",
                   description="A typed address is 404 for staff limited to one unit when `buyer_outside_unit` is true.")
    def post(self, request, pk):
        from .receipts import email_receipt
        order = order_for(request, pk, SELL)
        require_feature(order.makerspace, "shop.receipts")
        body = ShopReceiptEmailSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        typed = body.validated_data.get("email", "").strip().casefold()
        own = (order.buyer.email if order.buyer_id else order.guest_email) or ""
        if typed and typed != own.strip().casefold():  # a typed address carries the buyer's receipt elsewhere (2304)
            require_order_in_unit(request.user, order, SELL)
        return Response(email_receipt(order, body.validated_data.get("email", ""), actor=request.user,
                                      confirm_other=body.validated_data["confirm_other_address"]))
