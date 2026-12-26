from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.ascii_int import ascii_int
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.serializers_lending_history import (
    LendingHistoryResponseSerializer,
)
from apps.hardware_requests.display import requester_label
from apps.hardware_requests.models import HardwareRequestItem
from apps.hardware_requests.staff_names import lending_person
from apps.inventory.models import InventoryProduct
from apps.makerspaces.member_unit_scope import narrow_user_queryset


def _loan_payload(item, viewer, page):
    """`page` holds what one answer looks up once (`colleague_names.on_page`)."""
    if item is None:
        return None
    return {
        "id": item.id,
        "request_id": item.request_id,
        "requester_id": item.request.requester_id,
        "username": requester_label(item.request, viewer=viewer),
        "issued_at": item.request.issued_at,
        "quantity": item.issued_quantity,
        "issued_by": lending_person(page, item.request.makerspace_id, item.request.issued_by),
        "accepted_by": lending_person(page, item.request.makerspace_id, item.request.accepted_by),
    }


def _page(params):
    def number(key, default, high):
        raw = str(params.get(key, ""))
        if raw and not raw.strip("0"):
            return 0
        value = ascii_int(raw)
        return min(value, high) if value is not None else default

    return max(number("limit", 3, 50), 1), number("offset", 0, 100000)


class InventoryLendingHistoryView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin inventory"],
        summary="Per-item loan history (last borrower + paged loans)",
        description="`limit` (default 3, max 50) and `offset` page the loans, newest first.",
        parameters=[OpenApiParameter("limit", int, required=False), OpenApiParameter("offset", int, required=False)],
        responses={200: LendingHistoryResponseSerializer},
    )
    def get(self, request, pk):
        from apps.accounts import rbac

        # 593: no-standing and cross-tenant actors get 404; local staff without VIEW_AUDIT get 403.
        product = gate_local_action(request.user, rbac.Action.VIEW_AUDIT, InventoryProduct.objects.all(), pk=pk)
        limit, offset = _page(request.query_params)
        all_items = (
            HardwareRequestItem.objects.filter(
                product=product,
                issued_quantity__gt=0,
                request__issued_at__isnull=False,
                request__makerspace_id=product.makerspace_id,
            )
            .select_related(
                "request",
                "request__requester",
                "request__issued_by",
                "request__accepted_by",
            )
            .order_by("-request__issued_at", "-request__id")
        )
        # Decision 2204: staff limited to a unit see only their members' loans.
        all_items = narrow_user_queryset(all_items, request.user, product.makerspace_id,
                                         "request__requester_id", rbac.Action.VIEW_AUDIT)
        items = all_items[offset:offset + limit]
        page = {"request": request}
        recent = [_loan_payload(item, request.user, page) for item in items]
        last_borrower = _loan_payload(all_items.first(), request.user, page) if offset else (recent[0] if recent else None)
        return Response(
            {
                "product_id": product.id,
                "last_borrower": last_borrower,
                "recent": recent,
                "count": all_items.count(),
            }
        )
