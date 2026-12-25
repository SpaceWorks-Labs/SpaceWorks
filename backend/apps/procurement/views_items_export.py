from django.utils.translation import gettext
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.views import APIView

from apps.admin_api.exports import csv_response, xlsx_response
from apps.admin_api.permissions import IsActiveStaff, gate_local_any_action
from apps.accounts.rbac import Action
from apps.makerspaces.servability import servable_queryset
from apps.procurement import access, staff_names
from apps.procurement.models import ToBuyItem
from apps.procurement.serializers import ToBuyItemSerializer
from apps.procurement.views_common import (
    PROCUREMENT_ERROR_RESPONSES,
    STATUS_PARAM,
    apply_status_filter,
    require_tobuy,
)


@extend_schema(tags=["Procurement"])
class ToBuyExportView(APIView):
    permission_classes = [IsActiveStaff]
    serializer_class = ToBuyItemSerializer

    @extend_schema(
        summary="Export to-buy items as CSV or XLSX",
        parameters=[
            STATUS_PARAM,
            OpenApiParameter(
                "format", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=["csv", "xlsx"]
            ),
        ],
        responses={
            (200, "text/csv"): OpenApiTypes.STR,
            (200, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"): OpenApiTypes.BINARY,
            **PROCUREMENT_ERROR_RESPONSES,
        },
    )
    def get(self, request, makerspace_id, *args, **kwargs):
        space = gate_local_any_action(
            request.user, (Action.EDIT_INVENTORY, Action.MANAGE_PRINTING, Action.MANAGE_MAKERSPACE),
            servable_queryset(), field="pk", pk=makerspace_id, before=require_tobuy,
        )
        require_tobuy(space)
        fmt = request.query_params.get("format", "csv")
        if fmt not in {"csv", "xlsx"}:
            raise ValidationError({"format": gettext("Use csv or xlsx.")})
        items = access.scope_items(ToBuyItem.objects.all(), request.user, makerspace_id)
        items = (
            apply_status_filter(items, request)
            .select_related("created_by", "purchaser", "machine_type")
            .order_by("-created_at", "-id")
        )
        rows = [[
            "kind", "machine_type", "name", "quantity", "link", "status",
            "estimated_unit_cost", "estimated_currency", "vendor_name", "actual_unit_cost", "actual_currency", "purchaser",
            "ordered_at", "received_at", "added_by", "created_at",
        ]]
        cache = {}
        for item in items:
            known = staff_names.colleagues(request.user, item, cache)
            rows.append([
                item.kind,
                item.machine_type.name if item.machine_type else "Unassigned",
                item.name,
                item.quantity,
                item.link,
                item.status,
                item.estimated_unit_cost if item.estimated_unit_cost is not None else "",
                item.estimated_currency,
                item.vendor_name,
                item.actual_unit_cost if item.actual_unit_cost is not None else "",
                item.actual_currency,
                staff_names.username(known, item.purchaser),
                item.ordered_at.isoformat() if item.ordered_at else "",
                item.received_at.isoformat() if item.received_at else "",
                staff_names.username(known, item.created_by),
                item.created_at.isoformat(),
            ])
        if fmt == "xlsx":
            return xlsx_response(rows, "to-buy.xlsx")
        return csv_response(rows, "to-buy.csv")
