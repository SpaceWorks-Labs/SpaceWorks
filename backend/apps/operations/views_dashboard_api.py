from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.makerspaces.member_unit_scope import holds_space_wide
from apps.accounts import rbac
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.admin_api.permissions import IsActiveStaff
from apps.makerspaces.servability import servable_queryset
from apps.machines import role_scope
from apps.operations.views_dashboard_counts import DashboardSerializer, build_dashboard


@extend_schema(
    tags=["Dashboard"],
    summary="Staff operations counts, action-scoped widgets and handover queues",
    description=("Preserves the existing counters and adds report-backed widgets with chart specs. "
                 "Widgets require their own actions and source modules plus reports; machine data "
                 "uses assigned machine types. Handover-only actors receive queue tiles only. "
                 "Native staff sessions use local membership authority, without organization grants."),
    request=None,
    responses={
        200: DashboardSerializer,
        401: OpenApiResponse(ErrorSerializer, description="Authentication required."),
        403: OpenApiResponse(ErrorSerializer, description="Permission denied."),
        404: OpenApiResponse(ErrorSerializer, description="Makerspace not found."),
    },
)
class DashboardView(APIView):
    permission_classes = [IsActiveStaff]
    http_method_names = ["get", "head", "options"]

    def get(self, request, makerspace_id):
        makerspace = get_object_or_404(
            rbac.scope_by_makerspace(
                request.user,
                servable_queryset(),
                makerspace_field="id",
            ),
            pk=makerspace_id,
        )
        if _is_guest_only(request.user, makerspace.id):
            from .dashboard_handover import queue_only_dashboard
            return Response(queue_only_dashboard(request.user, makerspace))
        if not (
            rbac.can(request.user, rbac.Action.VIEW_INVENTORY, makerspace.id)
            or rbac.can(request.user, rbac.Action.MANAGE_PRINTING, makerspace.id)
            or rbac.can(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id)
            or rbac.can(request.user, rbac.Action.MANAGE_EVENTS, makerspace.id)
            or rbac.can(request.user, rbac.Action.MANAGE_BOOKINGS, makerspace.id)
            or rbac.can(request.user, rbac.Action.MANAGE_MEMBERS, makerspace.id)
            or rbac.can(request.user, rbac.Action.MANAGE_MACHINES, makerspace.id)
            or rbac.can(request.user, rbac.Action.VIEW_FINANCE, makerspace.id)
            # Decision 242(i): the Shop Manager and the Technician get a dashboard with their area's tiles.
            or rbac.can(request.user, rbac.Action.MANAGE_SHOP, makerspace.id)
            or rbac.can(request.user, rbac.Action.WORK_REPAIRS, makerspace.id)
        ):
            raise PermissionDenied()
        manages_machines = rbac.can(
            request.user, rbac.Action.MANAGE_MACHINES, makerspace.id
        )
        machine_scope = (
            role_scope.manage_scope_for(request.user, makerspace.id)
            if manages_machines
            else role_scope.EXEMPT
        )
        # Start with the shared role classification, then preserve the independent
        # programme/finance grants this dashboard also serves.
        manages_events = rbac.can(request.user, rbac.Action.MANAGE_EVENTS, makerspace.id)
        manages_bookings = rbac.can(request.user, rbac.Action.MANAGE_BOOKINGS, makerspace.id)
        can_view_finance = rbac.can(request.user, rbac.Action.VIEW_FINANCE, makerspace.id)
        # Programme grants are independent of machine scope. A mixed custom role
        # must keep its event/booking queues while machine rows remain narrowed.
        machine_only = role_scope.is_machine_only(request.user, makerspace.id) and not (
            manages_events or manages_bookings or can_view_finance
        )
        counts = (
            build_dashboard(
                makerspace,
                actor=request.user,
                include_hardware=rbac.can(request.user, rbac.Action.VIEW_INVENTORY, makerspace.id)
                or rbac.can(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id),
                include_machines=manages_machines
                or rbac.can(request.user, rbac.Action.MANAGE_PRINTING, makerspace.id)
                or rbac.can(request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id),
                machine_scope=machine_scope,
                machine_only=machine_only,
                direct_collect=role_scope.role_grants_directly(
                    request.user,
                    makerspace.id,
                    rbac.Action.COLLECT_SERVICE_REQUEST,
                ),
                include_events=manages_events,
                include_bookings=manages_bookings,
                include_failed_emails=holds_space_wide(  # the delivery log is whole-space (2251)
                    request.user, makerspace.id, (rbac.Action.MANAGE_MAKERSPACE,)
                ),
                include_pending_payments=rbac.can(
                    request.user, rbac.Action.MANAGE_MAKERSPACE, makerspace.id
                ) or can_view_finance,
            )
        )
        if rbac.can(request.user, rbac.Action.RECORD_PAYMENT, makerspace.id):
            from apps.payments.area_queue import area_payments
            from apps.payments.models import Payment

            counts["payments_to_record"] = area_payments(
                request.user, makerspace.pk, status=Payment.Status.PENDING,
            ).count()
        from .dashboard_attention import build_attention
        counts["attention"] = build_attention(request.user, makerspace)
        return Response(counts)


def _is_guest_only(user, makerspace_id):
    return rbac.is_handout_only(user, makerspace_id)
