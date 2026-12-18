from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.serializers_member_memberships import (
    AdminMembershipSerializer,
    MembershipCapabilitiesSerializer,
)
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces import membership_services
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_member_in_scope
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.servability import servable_queryset


def _membership_for_manager(actor, pk):
    # 593: local staff without MANAGE_MEMBERS get 403; no-standing actors and missing rows keep 404.
    gate_local_action(actor, rbac.Action.MANAGE_MEMBERS, MakerspaceMembership.objects.all(), pk=pk,
                      before=lambda sid: require_module(sid, "membership"))
    queryset = rbac.scope_by_action(
        actor,
        rbac.Action.MANAGE_MEMBERS,
        MakerspaceMembership.objects.select_related("makerspace", "user", "assigned_role"),
        field="makerspace_id",
    )
    membership = get_object_or_404(queryset, pk=pk)
    require_member_in_scope(actor, membership, rbac.Action.MANAGE_MEMBERS)  # decision 963: unit/grouping scope
    return membership


def _membership_for_verifier(actor, pk):
    manager_scope = rbac.scope_by_action(
        actor,
        rbac.Action.MANAGE_MEMBERS,
        MakerspaceMembership.objects.all(),
        field="makerspace_id",
    ).values("makerspace_id")
    delegate_scope = servable_queryset(
        rbac.scope_by_makerspace(
            actor,
            MakerspaceMembership.objects.filter(user=actor, status="active", can_verify=True),
        ),
        relation="makerspace",
    ).values("makerspace_id")
    if actor.is_superuser or actor.role == "superadmin":
        # Global actors already have manager scope in visible spaces. In a hidden
        # space only their membership's role may authorize verification; a
        # delegation flag must not restore withheld global authority.
        delegate_scope = delegate_scope.none()
    try:
        membership = get_object_or_404(
            MakerspaceMembership.objects.select_related("makerspace", "user", "assigned_role").filter(
                Q(makerspace_id__in=manager_scope) | Q(makerspace_id__in=delegate_scope)
            ),
            pk=pk,
        )
    except Http404:
        # 593: neither manager nor delegate, but local staff -> 403; no standing -> the original 404.
        gate_local_action(actor, rbac.Action.MANAGE_MEMBERS, MakerspaceMembership.objects.all(), pk=pk,
                      before=lambda sid: require_module(sid, "membership"))
        raise
    require_member_in_scope(actor, membership, rbac.Action.MANAGE_MEMBERS)  # decision 963: unit/grouping scope
    return membership


class AdminMembershipCapabilitiesView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Update a member's capabilities", tags=["Admin memberships"], description="Requires manage_members in this makerspace. Staff role administration and membership plan definitions require manage_makerspace.", request=MembershipCapabilitiesSerializer, responses={200: AdminMembershipSerializer, **ERRORS})
    def patch(self, request, pk):
        membership = _membership_for_manager(request.user, pk)
        require_module(membership.makerspace, "membership")
        serializer = MembershipCapabilitiesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if "can_refer" in serializer.validated_data:
            membership = membership_services.set_can_refer(request.user, membership, serializer.validated_data["can_refer"])
        if "can_verify" in serializer.validated_data:
            membership = membership_services.set_can_verify(request.user, membership, serializer.validated_data["can_verify"])
        return Response(AdminMembershipSerializer(membership, context={"actor": request.user}).data)


class AdminMembershipVerifyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Verify a member", request=None, tags=["Admin memberships"], description="Requires manage_members or an active membership with can_verify in this makerspace. Delegated verifiers cannot verify themselves.", responses={200: AdminMembershipSerializer, **ERRORS})
    def post(self, request, pk):
        membership = _membership_for_verifier(request.user, pk)
        require_module(membership.makerspace, "membership")
        membership = membership_services.verify_member(request.user, membership)
        return Response(AdminMembershipSerializer(membership, context={"actor": request.user}).data)


class AdminMembershipUnverifyView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Remove member verification", request=None, tags=["Admin memberships"], description="Requires manage_members or an active membership with can_verify in this makerspace. Delegated verifiers cannot unverify themselves.", responses={200: AdminMembershipSerializer, **ERRORS})
    def post(self, request, pk):
        membership = _membership_for_verifier(request.user, pk)
        require_module(membership.makerspace, "membership")
        membership = membership_services.unverify_member(request.user, membership)
        return Response(AdminMembershipSerializer(membership, context={"actor": request.user}).data)
