"""Delegated verification through member sessions, with the shared locked service."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.accounts import rbac

from apps.admin_api.permissions import active_user
from apps.admin_api.views_member_capabilities import _membership_for_verifier
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces import membership_services
from apps.makerspaces.space_relation import hide_from_strangers
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import narrow_memberships
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.servability import servable_queryset
from apps.constants import PRIVATE_NO_STORE


class MemberVerificationRequestSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField(min_value=1)
    verified = serializers.BooleanField()


class MemberVerificationResponseSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField()
    display_name = serializers.CharField()
    verified_at = serializers.DateTimeField(allow_null=True)


class PendingMemberVerificationSerializer(serializers.Serializer):
    membership_id = serializers.IntegerField(source="pk")
    display_name = serializers.SerializerMethodField()
    username = serializers.CharField(source="user.username")

    def get_display_name(self, membership) -> str:
        return membership.user.display_name or membership.user.username


class MemberVerificationView(GenericAPIView):
    # A member route, like the referral route: any authenticated active account. The
    # scoped lookup and the locked service decide whether it holds can_verify or MANAGE.
    permission_classes = [IsAuthenticated]
    pagination_class = PageNumberPagination
    serializer_class = MemberVerificationRequestSerializer

    @extend_schema(
        tags=["Memberships"], summary="List members awaiting verification",
        description="Lists unverified active members in scope for a delegated verifier.",
        responses={200: PendingMemberVerificationSerializer(many=True), **{
            code: ErrorSerializer for code in (401, 403, 404)
        }},
    )
    def get(self, request, makerspace_id):
        actor = request.user
        if not active_user(actor):
            raise PermissionDenied()
        delegations = servable_queryset(
            rbac.scope_by_makerspace(actor, MakerspaceMembership.objects.filter(
                makerspace_id=makerspace_id, user=actor, status="active", can_verify=True,
            )),
            relation="makerspace",
        )
        if not delegations.exists():
            raise NotFound()
        require_module(makerspace_id, "membership")
        rows = MakerspaceMembership.objects.filter(
            makerspace_id=makerspace_id, status="active", verified_at__isnull=True,
            user__is_active=True, user__access_status="active",
        ).exclude(user=actor).select_related("user").order_by("user__username", "pk")
        scoped = narrow_memberships(rows, actor, makerspace_id, rbac.Action.MANAGE_MEMBERS)
        page = self.paginate_queryset(scoped)
        response = self.get_paginated_response(PendingMemberVerificationSerializer(page, many=True).data)
        response["Cache-Control"] = PRIVATE_NO_STORE
        return response

    @extend_schema(
        tags=["Memberships"], summary="Set a member's verification status", request=MemberVerificationRequestSerializer,
        responses={200: MemberVerificationResponseSerializer, **{
            code: ErrorSerializer for code in (400, 401, 403, 404)
        }},
    )
    def post(self, request, makerspace_id):
        if not active_user(request.user):
            raise PermissionDenied()
        hide_from_strangers(request.user, makerspace_id)  # before the body: a stranger learns nothing about the space
        serializer = MemberVerificationRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        membership = _membership_for_verifier(request.user, data["membership_id"])
        if membership.makerspace_id != makerspace_id:
            raise NotFound()
        require_module(membership.makerspace, "membership")
        operation = membership_services.verify_member if data["verified"] else membership_services.unverify_member
        membership = operation(request.user, membership)
        return Response({
            "membership_id": membership.pk,
            "display_name": membership.user.display_name or membership.user.username,
            "verified_at": membership.verified_at,
        })
