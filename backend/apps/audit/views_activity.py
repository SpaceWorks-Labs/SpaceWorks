"""Decision 960 (item 8): the per-space activity feed.

`GET admin/makerspace/<id>/activity` -- the space's audit entries, newest first, 24 per page, with filters `actor`,
`area` (the category), `member` (a membership id), `start` (inclusive) and `end` (exclusive).

Scope, all applied BEFORE the filters:
* the audit-reader tenant and area scope of the plain audit list (`scope_audit_tenants` / `scope_audit_rows`), so a
  reader only sees the areas their actions open and nothing of another space;
* a viewer confined by unit or grouping scope (`member_unit_scope.allowed_member_ids`) only sees entries whose subject
  is a member in their scope, plus their own actions. An entry about a member carries `membership_id` in its stored
  metadata or targets the membership itself; an entry with no resolvable member subject is hidden from a scoped viewer
  (fail closed).

Rows use the audit presentation catalogue (`action_label`, the projected `meta`, `target_link`); `member_id` is the
member the entry is about so the page can link to their detail.
"""
from django.db.models import Q
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers

from apps.accounts import rbac
from apps.admin_api.list_options import StableOrderingFilter
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_audit import (
    AuditLogListFilterSerializer, AuditLogSerializer, apply_audit_filters,
)
from apps.audit.area_scope import area_q, scope_audit_rows, scope_audit_tenants
from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import ErrorSerializer
from rest_framework.pagination import PageNumberPagination

MEMBERSHIP_TARGET = "makerspaces.makerspacemembership"


class ActivityPagination(PageNumberPagination):
    page_size = 24


class ActivityFilterSerializer(AuditLogListFilterSerializer):
    member = serializers.IntegerField(required=False, min_value=1)


class ActivitySerializer(AuditLogSerializer):
    member_id = serializers.SerializerMethodField()
    member_user_id = serializers.SerializerMethodField(
        help_text="The member's account id: the console opens their page with `?member=<member_user_id>`.")

    def get_member_id(self, row) -> int | None:
        if row.target_type == MEMBERSHIP_TARGET and str(row.target_id).isdigit():
            return int(row.target_id)
        value = (row.meta or {}).get("membership_id")
        return value if isinstance(value, int) and not isinstance(value, bool) else None

    def get_member_user_id(self, row) -> int | None:
        member_id = self.get_member_id(row)
        if member_id is None:
            return None
        cache = self.context.setdefault("_member_users", {})
        if member_id not in cache:
            from apps.makerspaces.models import MakerspaceMembership
            cache[member_id] = MakerspaceMembership.all_tracks.filter(
                pk=member_id, makerspace_id=row.makerspace_id).values_list("user_id", flat=True).first()
        return cache[member_id]


def _about_members(ids):
    ids = list(ids)
    return (Q(target_type=MEMBERSHIP_TARGET, target_id__in=[str(i) for i in ids])
            | Q(meta__membership_id__in=ids))


@extend_schema(
    tags=["Admin activity"],
    summary="List the makerspace's activity feed",
    description=(
        "Audit entries of one makerspace, newest first, 24 per page, limited to the viewer's audit areas and, for a "
        "unit- or grouping-scoped viewer, to entries about members in their scope (plus their own actions). "
        "Filters: `actor`, `area`, `member` (membership id), `start` (inclusive), `end` (exclusive, range at most "
        "366 days). A makerspace where the viewer has no staff standing is a 404."),
    parameters=[ActivityFilterSerializer],
    responses={200: ActivitySerializer(many=True), **{code: ErrorSerializer for code in (400, 401, 403, 404)}},
)
class ActivityListView(generics.ListAPIView):
    serializer_class = ActivitySerializer
    permission_classes = [IsActiveStaff]
    pagination_class = ActivityPagination
    filter_backends = [StableOrderingFilter]
    ordering_fields = ["created_at"]
    ordering = ["-created_at", "-pk"]

    def get_queryset(self):
        filters = ActivityFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        data = filters.validated_data
        space_id = self.kwargs["makerspace_id"]
        queryset = AuditLog.objects.select_related("actor").filter(makerspace_id=space_id)
        queryset = scope_audit_rows(self.request.user, scope_audit_tenants(
            self.request.user, queryset, makerspace_id=space_id))
        if rbac.archived_makerspace_ids() and space_id in rbac.archived_makerspace_ids():
            return queryset.none()
        from apps.accounts.tenant_refusal import has_staff_standing
        if not has_staff_standing(self.request.user, space_id):
            # 593: a reader of space A asking about space B has no standing there, so B does not exist for them.
            raise Http404
        from apps.makerspaces.member_unit_scope import allowed_member_ids
        allowed = allowed_member_ids(self.request.user, space_id, rbac.Action.MANAGE_MEMBERS)
        if allowed is not None:
            # The viewer's own actions stay visible only when they name no member: one about a member who has since
            # left their scope must not keep exposing that member.
            names_member = Q(target_type=MEMBERSHIP_TARGET) | Q(meta__membership_id__isnull=False)
            queryset = queryset.filter(_about_members(allowed) | (Q(actor_id=self.request.user.pk) & ~names_member))
        if data.get("area"):
            queryset = queryset.filter(area_q({data["area"]}))
        if data.get("member"):
            queryset = queryset.filter(_about_members([data["member"]]))
        return apply_audit_filters(queryset, {k: v for k, v in data.items() if k not in ("member", "area", "makerspace")})
