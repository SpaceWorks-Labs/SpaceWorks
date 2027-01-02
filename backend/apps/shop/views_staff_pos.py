"""The front desk (`SELL_SHOP`): quote, sell, look up a member, and the cash drawer.

Cash sessions need `shop.cash_up`. Every seller sees and may close the space's open or closing
drawer, without its expected totals until the count is in (decision 2146); otherwise a seller
sees the sessions they opened and a shop manager sees every session of the space (Q-S10 (c)). Product images are public-bucket images with
the usual presign -> attach flow (`MANAGE_SHOP`).
"""

from django.utils.translation import gettext
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.list_options import page_schema
from apps.admin_api.permissions import IsActiveStaff
from apps.audit.command_retry import REPEAT_PARAMETER, mark_repeat

from .gates import MANAGE, SELL, object_space, require_feature, staff_space
from .models import ShopCashSession
from .serializers_public import ShopErrorSerializer, ShopQuoteSerializer
from .serializers_reports import ShopReportSerializer
from .serializers_staff import (
    ShopCashCloseSerializer, ShopCashOpenSerializer, ShopCashSessionSerializer, ShopMemberHitSerializer, ShopPosQuoteSerializer,
    ShopPosSaleSerializer, ShopSaleSerializer,
)
from .views_staff_catalogue import PAGE, page

TAGS = ["Admin shop"]
ERRORS = {code: ShopErrorSerializer for code in (400, 403, 404, 409)}


def _member(space, member_id, actor=None):
    if not member_id:
        return None
    from apps.accounts.models import User
    from apps.makerspaces.member_unit_scope import narrow_memberships
    from apps.makerspaces.models import MakerspaceMembership

    rows = MakerspaceMembership.objects.filter(makerspace=space, user_id=member_id, status="active")
    # Decision 963: a unit/grouping-limited cashier cannot price or sell to a member outside their scope.
    if not narrow_memberships(rows, actor, space.pk, SELL).exists():
        from .errors import ShopRefused
        raise ShopRefused("not_found", gettext("That person is not a member of this space."))
    return User.objects.get(pk=member_id)


class ShopPosQuoteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Quote a front-desk sale", request=ShopPosQuoteSerializer,
                   responses={200: ShopQuoteSerializer, **ERRORS})
    def post(self, request, makerspace_id):
        from .pricing import priced_basket, quote_payload
        space = staff_space(request.user, makerspace_id, SELL)
        body = ShopPosQuoteSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        member = _member(space, body.validated_data.get("member_id"), request.user)
        basket = priced_basket(space, body.validated_data["lines"], person=member, public=False)
        return Response(ShopQuoteSerializer(quote_payload(space, basket)).data)


class ShopPosSaleView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=ShopPosSaleSerializer,
                   parameters=[REPEAT_PARAMETER, OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER,
                                                description="Optional sale key. Whitespace is trimmed and the first "
                                                            "64 characters are used. A matching retry returns the original sale.")],
                   responses={201: ShopSaleSerializer, **ERRORS, 409: OpenApiResponse(
                       ShopErrorSerializer, description="Sale conflict, including `idempotency_key_reused` "
                                                        "or `cash_session_currency_mismatch`.")},
                   summary="Sell at the desk: stock out, payment recorded (cash, UPI or card), handed over")
    def post(self, request, makerspace_id):
        from .services_pos import pos_sale
        space = staff_space(request.user, makerspace_id, SELL)
        body = ShopPosSaleSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        order = pos_sale(space, actor=request.user, lines=data["lines"], member=_member(space, data.get("member_id"), request.user),
                         method=data["method"], reference=data.get("reference", ""),
                         received_at=data.get("received_at"), digest=data.get("quote_digest"),
                         receipt_email=data.get("receipt_email", ""),
                         idempotency_key=request.headers.get("Idempotency-Key", ""))
        return mark_repeat(Response(ShopSaleSerializer(order, context={"request": request}).data, status=201), order)


class ShopMemberLookupView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, parameters=[OpenApiParameter("q", str, OpenApiParameter.QUERY)],
                   responses={200: ShopMemberHitSerializer(many=True), **ERRORS},
                   summary="Find a member of this space by name or username (for member prices)")
    def get(self, request, makerspace_id):
        from apps.makerspaces.models import MakerspaceMembership
        space = staff_space(request.user, makerspace_id, SELL)
        term = (request.query_params.get("q") or "").strip()[:80]
        if len(term) < 2:
            return Response([])
        from apps.makerspaces.member_unit_scope import narrow_memberships
        rows = narrow_memberships(MakerspaceMembership.objects.filter(makerspace=space, status="active"), request.user,
                                  space.pk, SELL).filter(
            Q(user__username__icontains=term) | Q(user__display_name__icontains=term)).select_related("user")[:10]
        return Response([{"id": row.user_id, "name": row.user.get_full_name() or row.user.display_name
                          or row.user.username} for row in rows])


class ShopCashSessionListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(operation_id="api_v1_admin_makerspaces_shop_cash_sessions_list",
                   tags=TAGS, summary="List cash drawer sessions", parameters=PAGE,
                   responses={200: page_schema("ShopCashSessionPage", ShopCashSessionSerializer), **ERRORS})
    def get(self, request, makerspace_id):
        from apps.makerspaces.member_unit_scope import holds_space_wide

        space = require_feature(staff_space(request.user, makerspace_id, SELL), "shop.cash_up")
        rows = ShopCashSession.objects.filter(makerspace=space)
        if not holds_space_wide(request.user, space.pk, (MANAGE,)):  # past takings span every unit (decision 2304)
            unfinished = Q(status__in=(ShopCashSession.Status.OPEN, ShopCashSession.Status.CLOSING))
            rows = rows.filter(Q(opened_by=request.user) | unfinished)
        return page(request, rows, ShopCashSessionSerializer)

    @extend_schema(tags=TAGS, request=ShopCashOpenSerializer, responses={201: ShopCashSessionSerializer, **ERRORS},
                   summary="Open the cash drawer with a float")
    def post(self, request, makerspace_id):
        from .services_cash import open_cash
        space = require_feature(staff_space(request.user, makerspace_id, SELL), "shop.cash_up")
        body = ShopCashOpenSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        session = open_cash(space, actor=request.user, opening_float=body.validated_data["opening_float"])
        return Response(ShopCashSessionSerializer(session, context={"request": request}).data, status=201)


def _session(request, pk, action=SELL):
    session = get_object_or_404(ShopCashSession.objects.select_related("makerspace"), pk=pk)
    require_feature(object_space(request.user, session.makerspace_id, action, "ShopCashSession"), "shop.cash_up")
    return session


class ShopCashSessionCloseView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=ShopCashCloseSerializer, responses={200: ShopCashSessionSerializer, **ERRORS},
                   summary="Close with the counted cash (a second person confirms when the check is on)")
    def post(self, request, pk):
        from .services_cash import close_cash
        body = ShopCashCloseSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        closed = close_cash(_session(request, pk), actor=request.user, **body.validated_data)
        return Response(ShopCashSessionSerializer(closed, context={"request": request}).data)


class ShopCashSessionConfirmView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, request=None, responses={200: ShopCashSessionSerializer, **ERRORS},
                   summary="Second-person check of a cash-up",
                   description="Staff limited to one unit get 403 `unit_scope_forbids`: the count holds every unit's sales.")
    def post(self, request, pk):
        from .services_cash import confirm_cash
        confirmed = confirm_cash(_session(request, pk), actor=request.user)
        return Response(ShopCashSessionSerializer(confirmed, context={"request": request}).data)


class ShopReportView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, parameters=[OpenApiParameter("from", str, OpenApiParameter.QUERY),
                                          OpenApiParameter("to", str, OpenApiParameter.QUERY)],
                   responses={200: ShopReportSerializer, **ERRORS},
                   summary="Shop money and sales for the Shop Manager (no view_finance needed, #137)",
                   description="Totals of the whole space: staff limited to one unit get 403 `unit_scope_forbids`.")
    def get(self, request, makerspace_id):
        from apps.makerspaces.local_time import local_day_bounds
        from apps.operations.reports_shop import shop_summary
        from datetime import date

        from apps.makerspaces.member_unit_scope import require_space_wide

        space = staff_space(request.user, makerspace_id, MANAGE)
        require_space_wide(request.user, space.pk, MANAGE)  # the sales of every unit (decisions 2204, 2304)
        raw_start, raw_end = request.query_params.get("from"), request.query_params.get("to")
        try:
            start = local_day_bounds(space, date.fromisoformat(raw_start))[0] if raw_start else None
            end = local_day_bounds(space, date.fromisoformat(raw_end))[1] if raw_end else None
        except (ValueError, OverflowError):
            return Response({"detail": gettext("Use YYYY-MM-DD."), "code": "invalid_date"}, status=400)
        return Response(ShopReportSerializer(shop_summary(space, start, end)).data)
