"""Staff queue for public invitation requests: list, invite, decline.

`MANAGE_MEMBERS` surfaces, module-gated by `membership`. "Invite" calls the ordinary
`membership_services.invite_membership`, so the invitation it produces is subject to the
same role non-escalation and community/staff discrimination as one typed in by hand.
"""
from django.db.models import Case, When
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.list_options import PAGE_PARAMETER, page_schema, paginated_response
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.views_roles import ERRORS
from apps.admin_api.serializers_member_memberships import RoleIdSerializer
from apps.admin_api.serializers_membership_plans import InvitationRequestSerializer
from apps.admin_api.views_member_memberships import _makerspace as manageable_makerspace
from apps.makerspaces.guards import require_module
from apps.makerspaces.invitation_request_services import decline_request, invite_from_request
from apps.makerspaces.member_unit_scope import require_space_wide
from apps.makerspaces.models import InvitationRequest, MakerspaceRole

INVALID = OpenApiResponse(description="Invalid input or request already handled.")


def _row(actor, pk):
    # 593(1): staff with standing but without MANAGE_MEMBERS get 403 (after the membership switch); no standing keeps 404.
    gate_local_action(actor, rbac.Action.MANAGE_MEMBERS, InvitationRequest.objects.all(), pk=pk,
                      before=lambda sid: require_module(sid, "membership"))
    row = get_object_or_404(
        rbac.scope_by_action(
            actor,
            rbac.Action.MANAGE_MEMBERS,
            InvitationRequest.objects.select_related("makerspace"),
        ),
        pk=pk,
    )
    require_module(manageable_makerspace(actor, row.makerspace_id), "membership")
    require_space_wide(actor, row.makerspace_id, rbac.Action.MANAGE_MEMBERS)  # decision 2188
    return row


class InvitationRequestListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.",
        operation_id="api_v1_admin_makerspaces_invitation_requests_list",
        summary="List invitation requests (optionally filtered by ?status=)",
        parameters=[PAGE_PARAMETER],
        responses={200: page_schema("PaginatedInvitationRequestList", InvitationRequestSerializer,
                                    pending_count=serializers.IntegerField()), **ERRORS},
    )
    def get(self, request, makerspace_id):
        makerspace = require_module(
            manageable_makerspace(request.user, makerspace_id), "membership"
        )
        # Applicants have no membership, so they are in nobody's unit (decision 2188).
        require_space_wide(request.user, makerspace.pk, rbac.Action.MANAGE_MEMBERS)
        rows = InvitationRequest.objects.filter(makerspace=makerspace)
        pending = rows.filter(status=InvitationRequest.Status.PENDING).count()
        wanted = request.query_params.get("status")
        if wanted in InvitationRequest.Status.values:
            rows = rows.filter(status=wanted)
        order = Case(When(status=InvitationRequest.Status.PENDING, then=0),
                     When(status=InvitationRequest.Status.INVITED, then=1), default=2)
        response = paginated_response(
            request, self, rows.order_by(order, "-created_at", "-pk"),
            lambda page: InvitationRequestSerializer(page, many=True).data)
        response.data["pending_count"] = pending
        return response


class InvitationRequestInviteView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.",
        summary="Turn an invitation request into a membership invitation",
        request=RoleIdSerializer,
        responses={200: InvitationRequestSerializer, 400: INVALID, **ERRORS},
    )
    def post(self, request, pk):
        row = _row(request.user, pk)
        serializer = RoleIdSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = get_object_or_404(
            MakerspaceRole.objects.filter(makerspace_id=row.makerspace_id),
            pk=serializer.validated_data["role_id"],
        )
        return Response(InvitationRequestSerializer(invite_from_request(request.user, row, role)).data)


class InvitationRequestDeclineView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.",
        summary="Decline an invitation request",
        request=None,
        responses={200: InvitationRequestSerializer, 400: INVALID, **ERRORS},
    )
    def post(self, request, pk):
        row = _row(request.user, pk)
        return Response(InvitationRequestSerializer(decline_request(request.user, row)).data)
