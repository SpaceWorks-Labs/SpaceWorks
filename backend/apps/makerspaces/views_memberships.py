from apps.accounts import rbac
from apps.accounts.rbac_roles import additional_roles_prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import serializers
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.admin_api.permissions import active_user
from apps.accounts.models import User
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module
from apps.makerspaces.membership_services import request_membership
from apps.makerspaces.models import MakerspaceMembership, MakerspaceWaiver, MembershipRequest
from apps.makerspaces.serializers_memberships import (
    MembershipOutcomeSerializer,
    MembershipRequestCreateSerializer,
    MemberWaiverResponseSerializer,
    MyMembershipsSerializer,
)
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.waiver_services import accept_waiver
from apps.makerspaces.waiver_state import acceptance_on_file, current_acceptance

ERRORS = {400: ErrorSerializer, 401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer,
          409: ErrorSerializer, 423: ErrorSerializer, 429: ErrorSerializer, 503: ErrorSerializer}


def _membership(user, makerspace_id):
    return get_object_or_404(
        servable_queryset(MakerspaceMembership.objects.select_related("makerspace", "assigned_role").prefetch_related(additional_roles_prefetch()).filter(
            user=user, user__is_active=True, user__access_status=User.AccessStatus.ACTIVE,
            makerspace_id=makerspace_id, status="active"
        ), relation="makerspace")
    )


class PublicMembershipRequestView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "membership_request"

    @extend_schema(
        summary="Request membership",
        tags=["Memberships"],
        request=MembershipRequestCreateSerializer,
        responses={201: MembershipOutcomeSerializer, **ERRORS},
    )
    def post(self, request, makerspace_slug):
        if not active_user(request.user):
            raise PermissionDenied()
        makerspace = get_object_or_404(servable_queryset(), slug=makerspace_slug)
        require_module(makerspace, "membership")
        serializer = MembershipRequestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        outcome = request_membership(request.user, makerspace, data.get("application_answers"),
                                     plan_id=data.get("plan_id"), invite_code=data.get("invite_code") or None,
                                     unit_code=data.get("unit_code") or None, join_fields=data.get("join_fields"),
                                     grouping_values=data.get("grouping_values"))
        return Response(MembershipOutcomeSerializer(outcome).data, status=201)


class MyMembershipsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="List my memberships",
        tags=["Memberships"], responses={200: MyMembershipsSerializer, **ERRORS})
    def get(self, request):
        if not active_user(request.user):
            raise PermissionDenied()
        memberships = servable_queryset(
            MakerspaceMembership.objects.filter(user=request.user), relation="makerspace"
        ).select_related("makerspace", "assigned_role").prefetch_related(additional_roles_prefetch())
        requests = servable_queryset(
            MembershipRequest.objects.filter(user=request.user), relation="makerspace"
        ).select_related("makerspace", "admission_payment")
        rows = []
        for membership in memberships:
            active = MakerspaceWaiver.objects.filter(makerspace=membership.makerspace, is_active=True).first()
            rows.append({"makerspace": {"slug": membership.makerspace.slug, "name": membership.makerspace.name},
                         "membership_status": membership.status,
                         "role": membership.assigned_role.name if membership.assigned_role_id else membership.get_role_display(),
                         "actions": sorted(rbac.actions_for_membership(membership)),
                         "can_refer": membership.can_refer,
                         "can_verify": membership.can_verify,
                         "verified_at": membership.verified_at,
                         "referrals_enabled": membership.makerspace.referrals_enabled,
                         "waiver_accepted": acceptance_on_file(membership),
                         "waiver_acceptance_required": bool(active and not current_acceptance(membership, active_waiver=active))})
        return Response({"memberships": rows, "requests": [
            {"id": item.pk, "makerspace": {"id": item.makerspace_id, "slug": item.makerspace.slug, "name": item.makerspace.name},
             "state": item.state, "kind": item.kind,
             "admission_payment": {"id": item.admission_payment_id, "status": item.admission_payment.status,
                                   "amount": str(item.admission_payment.amount), "currency": item.admission_payment.currency} if item.admission_payment_id else None,
             "expires_at": item.expires_at}
            for item in requests
        ]})


def _member_or_pass_holder(user, makerspace_id):
    """Read access to the waiver text: an active member, or a holder of a live guest pass (0.12.0).

    A guest must read the waiver before accepting it, and acceptance itself stays behind the
    staff-witnessed guest-pass flow; this admits the holder to the read-only text only.
    """
    try:
        return _membership(user, makerspace_id)
    except Http404:
        from apps.makerspaces.models import Makerspace
        from apps.presence.guest_guard import planning_pass_for
        space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
        if planning_pass_for(user, space) is None:  # m20: a pass that has not started yet can read the waiver
            raise
        return None


class MemberWaiverView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Read the current member waiver",
        tags=["Memberships"],
        responses={200: MemberWaiverResponseSerializer, **ERRORS},
    )
    def get(self, request, makerspace_id):
        if not active_user(request.user):
            raise PermissionDenied()
        _member_or_pass_holder(request.user, makerspace_id)
        waiver = MakerspaceWaiver.objects.filter(makerspace_id=makerspace_id, is_active=True).first()
        if waiver is None:
            return Response({"has_waiver": False})
        return Response({"has_waiver": True, "body": waiver.body, "version": waiver.version})


class MemberWaiverAcceptView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        summary="Accept the current member waiver",
        request=None, tags=["Memberships"], responses={200: inline_serializer("WaiverAcceptResponse", {"accepted": serializers.BooleanField(), "version": serializers.CharField(allow_null=True)}), **ERRORS})
    def post(self, request, makerspace_id):
        if not active_user(request.user):
            raise PermissionDenied()
        membership = _membership(request.user, makerspace_id)
        membership, waiver = accept_waiver(membership)
        return Response({"accepted": waiver is not None, "version": waiver.version if waiver else None})
