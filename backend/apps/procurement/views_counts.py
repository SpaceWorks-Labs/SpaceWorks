"""To-Buy queue counts and list search docs (UX-PRO-FIX-2, DEEP-UX-4 follow-up 1).

The list is a capped array (no pager envelope), so its status tabs could not say how many rows each
holds. `ToBuyCountsView` counts the SAME rows the list returns -- same procurement scope, stream and
machine-type visibility, same `q` search -- per status. The counts endpoint returns zero without
procurement authority. The list endpoint instead uses the local staff refusal policy.

This lives beside `views_items` rather than in it on purpose: the D04 time census binds every
operation's fingerprint to its module's imports, so editing `views_items`' imports would silently
invalidate another lane's reviewed pin there. It reuses that module's scope helpers (one-way import,
no cycle).
"""
from django.db.models import Count
from drf_spectacular.utils import extend_schema, extend_schema_view, inline_serializer
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.procurement import access
from apps.procurement.models import ToBuyItem
from apps.procurement.views_common import PROCUREMENT_ERROR_RESPONSES, SEARCH_PARAM, apply_search_filter, require_tobuy
from apps.procurement.views_items_export import ToBuyExportView
from apps.procurement.views_items import ToBuyListCreateView, _procurement_scope, _scoped_items, _scoped_makerspace

# The list and its export already apply `q` (through `apply_status_filter`); this adds the parameter to their OpenAPI entries.
extend_schema_view(get=extend_schema(parameters=[SEARCH_PARAM]))(ToBuyListCreateView)
extend_schema_view(get=extend_schema(parameters=[SEARCH_PARAM]))(ToBuyExportView)

COUNTS_RESPONSE = inline_serializer("ToBuyCounts", fields={
    "total": serializers.IntegerField(),
    "status_counts": serializers.DictField(child=serializers.IntegerField(),
                                           help_text="Rows per status; every status is present, zero when empty."),
})


@extend_schema(tags=["Procurement"])
class ToBuyCountsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Count to-buy items per status", parameters=[SEARCH_PARAM],
                   responses={200: COUNTS_RESPONSE, **PROCUREMENT_ERROR_RESPONSES})
    def get(self, request, makerspace_id):
        counts = dict.fromkeys(ToBuyItem.Status.values, 0)
        scope = _procurement_scope(request.user)
        if scope is rbac.ALL or makerspace_id in scope:
            require_tobuy(_scoped_makerspace(request.user, makerspace_id))
            rows = apply_search_filter(access.scope_items(_scoped_items(request.user), request.user, makerspace_id), request)
            for row in rows.order_by().values("status").annotate(n=Count("id")):
                counts[row["status"]] = row["n"]
        return Response({"total": sum(counts.values()), "status_counts": counts})
