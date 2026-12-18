from django.utils.translation import gettext
from apps.core.lock_order import lock_makerspace
from apps.accounts.staff_identity import person_q
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.rbac_roles import additional_roles_prefetch
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_memberships import (
    MembershipCreateSerializer,
    MembershipListSerializer,
    MembershipRoleAssignSerializer,
)
from apps.admin_api.serializers_payment_summary import scoped_payment_context
from apps.admin_api.serializers_role_sets import ROLE_SET_VALIDATION_ERROR, resolve_role_set
from apps.admin_api.services_staff import attach_staff_membership
from apps.admin_api.views_roles import ERRORS, _makerspace
from apps.admin_api.views_member_memberships import _makerspace as member_makerspace
from apps.audit import services as audit
from apps.makerspaces import role_services
from apps.makerspaces.member_unit_scope import narrow_memberships
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment


class MembershipListCreateView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="List makerspace members",
        tags=["Admin memberships"],
        description="Requires manage_members in this makerspace. Staff creation and role administration require manage_makerspace.",
        responses={200: MembershipListSerializer(many=True), **ERRORS},
    )
    def get(self, request, makerspace_id):
        makerspace = member_makerspace(request.user, makerspace_id)
        memberships = (
            MakerspaceMembership.objects.filter(person_q("user__"), makerspace=makerspace)
            .select_related("user", "makerspace", "assigned_role").prefetch_related(additional_roles_prefetch())
            .order_by("user__username")
        )
        memberships = list(narrow_memberships(memberships, request.user, makerspace.pk, rbac.Action.MANAGE_MEMBERS))
        context = scoped_payment_context(
            request.user,
            rbac.Action.VIEW_FINANCE,
            Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
            [membership.pk for membership in memberships],
        )
        return Response(
            MembershipListSerializer(
                memberships,
                many=True,
                context=context,
            ).data
        )

    @extend_schema(
        summary="Add a makerspace member",
        tags=["Admin memberships"],
        description="Requires manage_makerspace. Create or reattach staff with exactly one of role_id or role_ids (the complete set). Space Manager and Member are exclusive; unknown or foreign IDs return 404.",
        request=MembershipCreateSerializer,
        responses={201: MembershipListSerializer, **ERRORS, 400: ROLE_SET_VALIDATION_ERROR},
    )
    def post(self, request, makerspace_id):
        makerspace = _makerspace(request.user, makerspace_id)
        serializer = MembershipCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        roles = resolve_role_set(makerspace, data)
        if any(role.slug != "member" for role in roles):
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"roles": gettext("Use the staff-accounts lifecycle API to create staff.")})
        with transaction.atomic():
            # Authority checks lock the actor membership; acquire its makerspace
            # first, matching assignment and lifecycle writers' lock order.
            makerspace = lock_makerspace(makerspace.pk, role="write")
            role_services.can_assign_roles(request.user, makerspace, roles)
            membership, created = attach_staff_membership(
                actor=request.user,
                makerspace=makerspace,
                roles=roles,
                username=data["username"],
                email=data.get("email", ""),
                first_name=data.get("first_name", ""),
                last_name=data.get("last_name", ""),
                password=data.get("password", ""),
            )
            audit.record(
                request.user,
                "staff.created" if created else "staff.membership_updated",
                makerspace=makerspace,
                target=membership.user,
                meta={"role_ids": [role.pk for role in roles],
                      "role_slugs": [role.slug for role in roles]},
            )
        membership = (
            MakerspaceMembership.objects.select_related("user", "makerspace", "assigned_role").prefetch_related(additional_roles_prefetch())
            .get(pk=membership.pk)
        )
        context = scoped_payment_context(
            request.user,
            rbac.Action.VIEW_FINANCE,
            Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
            [membership.pk],
        )
        return Response(
            MembershipListSerializer(membership, context=context).data,
            status=status.HTTP_201_CREATED,
        )


class MembershipRoleAssignView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="Update a member's role assignment",
        tags=["Admin memberships"],
        description="Requires manage_makerspace. Replace the complete role set using exactly one of role_id or role_ids. Duplicate IDs are ignored; Space Manager and Member are exclusive. Unknown or foreign IDs return 404.",
        request=MembershipRoleAssignSerializer,
        responses={200: MembershipListSerializer, **ERRORS, 400: ROLE_SET_VALIDATION_ERROR},
    )
    def patch(self, request, makerspace_id, membership_id):
        makerspace = _makerspace(request.user, makerspace_id)
        membership = get_object_or_404(
            MakerspaceMembership.both_tracks().filter(makerspace=makerspace), pk=membership_id
        )
        serializer = MembershipRoleAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if membership.status != "active":
            # Same rule as the staff-roles API: restore a revoked row before changing its roles.
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"detail": gettext("Only active memberships can change role.")})
        roles = resolve_role_set(makerspace, serializer.validated_data)
        membership = role_services.set_membership_roles(
            makerspace=makerspace,
            actor=request.user,
            membership=membership,
            roles=roles,
        )
        membership = (
            MakerspaceMembership.track_manager(membership.track)
            .select_related("user", "makerspace", "assigned_role").prefetch_related(additional_roles_prefetch())
            .get(pk=membership.pk)
        )
        context = scoped_payment_context(
            request.user,
            rbac.Action.VIEW_FINANCE,
            Payment.SubjectType.MAKERSPACE_MEMBERSHIP,
            [membership.pk],
        )
        return Response(MembershipListSerializer(membership, context=context).data)
