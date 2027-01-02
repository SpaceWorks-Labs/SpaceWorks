from django.utils.translation import gettext
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import generics
from apps.admin_api.list_options import StableOrderingFilter
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_audit import (
    AuditLogNameFilterSerializer,
    AuditLogSerializer,
    apply_audit_filters,
)
from apps.audit.area_scope import area_q, scope_audit_rows, scope_audit_tenants
from apps.audit.guarded_entries import EntrySession
from apps.audit.member_scope import known_actor_q, scope_audit_members
from apps.audit.person_filter import filter_person
from apps.admin_api.serializers_users import (
    StaffCreateSerializer,
    StaffMembershipSerializer,
)
from apps.audit.models import AuditLog
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.models import MakerspaceMembership

# Compatibility listings keep their existing non-manager role scope. Granting and
# changing staff roles go through the staff-roles API instead.
_SM_DELEGABLE_ROLES = (
    MakerspaceMembership.Role.INVENTORY_MANAGER,
    MakerspaceMembership.Role.MACHINE_MANAGER,
    MakerspaceMembership.Role.EVENT_MANAGER,
    MakerspaceMembership.Role.BOOKING_MANAGER,
    MakerspaceMembership.Role.HANDOVER,
    MakerspaceMembership.Role.TECHNICIAN,
    MakerspaceMembership.Role.SHOP_MANAGER,
)


@extend_schema_view(
    get=extend_schema(summary="List legacy staff memberships"),
    post=extend_schema(summary="Retired legacy staff membership creation"),
)
@extend_schema(tags=["Admin users"])
class StaffListCreateView(RecentReauthenticationMixin, generics.ListCreateAPIView):
    serializer_class = StaffMembershipSerializer
    permission_classes = [IsActiveStaff]

    def get_queryset(self):
        target_role = self.kwargs["role"]
        scope = rbac.makerspaces_for_action(self.request.user, rbac.Action.MANAGE_STAFF)
        queryset = MakerspaceMembership.staff_tracks.select_related("user", "makerspace").filter(
            role=target_role
        )
        if scope is rbac.ALL:
            return queryset.order_by("user__username")
        manage_scope = rbac.makerspaces_for_action(
            self.request.user,
            rbac.Action.MANAGE_MAKERSPACE,
        )
        if not manage_scope:
            # Staff standing (IsActiveStaff) without the action anywhere: 403, not a 200 empty list (593(1)/(2)).
            raise PermissionDenied()
        if target_role in _SM_DELEGABLE_ROLES:
            if manage_scope is rbac.ALL:
                return queryset.order_by("user__username")
            from apps.makerspaces.staff_limits import narrow_staff_across_spaces
            queryset = queryset.filter(makerspace_id__in=manage_scope)
            return narrow_staff_across_spaces(queryset, self.request.user, manage_scope).order_by("user__username")
        return queryset.none()

    @extend_schema(
        description="Retired writer. Grant staff roles through `admin/makerspaces/<id>/staff-roles/`.",
        deprecated=True,
        request=StaffCreateSerializer,
        responses={**{
            code: ErrorSerializer for code in (400, 401, 403, 404)
        }},
    )
    def create(self, request, *args, **kwargs):
        serializer = StaffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if not rbac.can(request.user, rbac.Action.MANAGE_MAKERSPACE, data["makerspace_id"]):
            raise PermissionDenied()
        raise ValidationError({"detail": gettext("Grant staff roles through the staff-roles API.")})


@extend_schema(tags=["Admin users"], summary="Revoke a staff row (legacy route)", responses={204: None})
class MembershipRevokeView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(request=None, responses={204: None, **{code: ErrorSerializer for code in (400, 401, 403, 404, 423, 503)}})
    def delete(self, request, pk):
        from django.shortcuts import get_object_or_404
        from apps.accounts.staff_account_lifecycle import revoke

        from apps.admin_api.permissions import gate_local_action

        # 593/733: staff standing without manage_makerspace is 403; foreign or unknown ids stay 404.
        membership = gate_local_action(
            request.user, rbac.Action.MANAGE_MAKERSPACE,
            MakerspaceMembership.both_tracks().select_related("makerspace"), pk=pk)
        if membership.track != MakerspaceMembership.Track.STAFF:
            raise ValidationError({"detail": gettext("Use the community membership revocation workflow.")})
        revoke(request.user, membership.makerspace_id, membership.pk,
               reason="Removed through legacy staff console")
        return Response(status=204)


class AuditLogPagination(PageNumberPagination):
    page_size = 24


@extend_schema(
    tags=["Admin users"],
    summary="List audit log entries",
    description=(
        "Tenant- and audit-reader-scoped rows, newest first, 24 per page. Decision 219(e): "
        "the superadmin and a Space Manager read the whole space; any other reader reads "
        "only the rows of the areas their actions open there. A reader is a VIEW_AUDIT holder "
        "or, since 219(e-1), a holder of an area action (for example manage_machines, "
        "manage_events, manage_bookings, manage_shop or a Technician action) without "
        "VIEW_AUDIT; handover-desk actions alone admit no one. `area` narrows further; an "
        "area the reader does not hold yields an empty page. `meta` is the "
        "presentation-catalogue projection, never the raw stored metadata; unknown or "
        "dynamically built actions expose `{}`. `start` is inclusive, `end` exclusive, and "
        "a start/end range may span at most 366 days. A valid but out-of-scope makerspace "
        "yields an empty page. Entries about prize money, event payouts, travel support and the ledger entries behind "
        "them always count, but only a browser session reads who did them, their target and their details: elsewhere "
        "they carry `browser_only`, and no filter by `actor`, `person` or `target_id` finds them."
    ),
    parameters=[AuditLogNameFilterSerializer, OpenApiParameter("ordering", str, enum=["created_at", "-created_at", "action", "-action", "target_type", "-target_type"]),
                OpenApiParameter("platform_only", bool, description="Only platform-level rows (no makerspace). Superadmin scope only.")],
    responses={200: AuditLogSerializer(many=True), **{code: ErrorSerializer for code in (400, 401, 403, 404)}},
)
class AuditLogListView(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    permission_classes = [IsActiveStaff]
    pagination_class = AuditLogPagination
    filter_backends = [StableOrderingFilter]
    ordering_fields = ["created_at", "action", "target_type"]
    ordering = ["-created_at", "-pk"]

    def get_queryset(self):
        filters = AuditLogNameFilterSerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        queryset = AuditLog.objects.select_related("actor").order_by("-created_at", "-pk")
        # Tenant/action scope, the reader's areas (#219e) and archived spaces are applied
        # BEFORE user filters.
        queryset = scope_audit_tenants(self.request.user, queryset)
        queryset = scope_audit_rows(self.request.user, queryset)
        # Staff limited to a member unit read the same people here as in the activity feed.
        queryset = scope_audit_members(self.request.user, queryset)
        if filters.validated_data.get("area"):
            queryset = queryset.filter(area_q({filters.validated_data["area"]}))
        archived = rbac.archived_makerspace_ids()
        if archived:
            queryset = queryset.exclude(makerspace_id__in=archived)
        if self.request.query_params.get("platform_only") in ("1", "true"):
            # #190: the platform's own rows (announcements, plans, platform settings) carry
            # no makerspace; only the superadmin's scope contains any.
            queryset = queryset.filter(makerspace__isnull=True)
        queryset = EntrySession(self.request).searchable(queryset, filters.validated_data)
        queryset = filter_person(self.request.user, queryset, filters.validated_data.get("person"))
        return apply_audit_filters(queryset, filters.validated_data, lambda: known_actor_q(self.request.user))
