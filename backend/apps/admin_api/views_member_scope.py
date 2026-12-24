from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from rest_framework.exceptions import ValidationError
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.accounts.rbac_roles import additional_roles_prefetch
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_member_scope import (
    MemberMachineScopeSerializer, MemberMachineScopeWriteSerializer,
)
from apps.admin_api.views_roles import ERRORS, _makerspace
from apps.machines import member_scope_services as scopes
from apps.makerspaces.models import MakerspaceMembership


def _membership(actor, makerspace, membership_id):
    from apps.makerspaces.staff_limits import narrow_staff_rows
    # Machine scopes hang off staff-track rows (one account per person).
    rows = rbac.scope_by_action(actor, rbac.Action.MANAGE_MAKERSPACE,
                               MakerspaceMembership.staff_tracks.filter(makerspace=makerspace))
    rows = narrow_staff_rows(rows, actor, makerspace.pk)  # 2240: another unit's staff look missing
    return get_object_or_404(rows.select_related("assigned_role").prefetch_related(
        additional_roles_prefetch(),
    ), pk=membership_id, makerspace=makerspace)


def _payload(makerspace, membership):
    return {
        "membership_id": membership.pk,
        "scoping_applies": scopes.scoping_applies(membership),
        "machine_type_ids": scopes.current_scope(membership),
        "machine_ids": scopes.current_machine_scope(membership),
        "available_machine_types": [
            {"id": row.pk, "name": row.name, "slug": row.slug,
             "is_global": row.makerspace_id is None}
            for row in scopes.assignable_machine_types(makerspace)
        ],
        "available_machines": list(scopes.assignable_machines(makerspace).values("id", "name", "machine_type_id")),
    }


class MemberMachineScopeView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Read a staff member's machine scope", tags=["Admin memberships"],
                   description="Requires manage_makerspace in this makerspace.",
                   responses={200: MemberMachineScopeSerializer, **ERRORS})
    def get(self, request, makerspace_id, membership_id):
        space = _makerspace(request.user, makerspace_id)
        membership = _membership(request.user, space, membership_id)
        return Response(MemberMachineScopeSerializer(_payload(space, membership)).data)

    @extend_schema(summary="Set a staff member's machine scope", tags=["Admin memberships"],
                   description="Requires manage_makerspace and recent reauthentication. Scope loss queues a mandatory private security confirmation; gains queue an optional operational notice. Replaces the member's type scope and/or individual-machine scope (a list left out is kept); the reach is the union. Exempt or memberships without a Machine Manager/Technician role return 409.",
                   request=MemberMachineScopeWriteSerializer,
                   responses={200: MemberMachineScopeSerializer, **ERRORS})
    def put(self, request, makerspace_id, membership_id):
        space = _makerspace(request.user, makerspace_id)
        membership = _membership(request.user, space, membership_id)
        serializer = MemberMachineScopeWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if membership.status != "active":
            # Same rule as the staff-roles API: restore a revoked row before changing its scope.
            raise ValidationError({"detail": gettext("Restore this staff row before changing it.")})
        scopes.set_member_machine_scope(makerspace=space, membership=membership,
                                       actor=request.user, **serializer.validated_data)
        membership = _membership(request.user, space, membership_id)
        return Response(MemberMachineScopeSerializer(_payload(space, membership)).data)
