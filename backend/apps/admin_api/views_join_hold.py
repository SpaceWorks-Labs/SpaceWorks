"""Decision 975 staff routes: put a pending join request on hold, and resume it.

Both need `manage_members` in the space, a recent re-authentication, and the request inside the caller's unit and
grouping scope (anything else is 404). Hold needs `membership.hold_requests` (404 when off); resuming only needs the
`membership` module, so switching Hold off never strands a held request. The services own the rules and the audit.
"""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.reauthentication_permissions import RecentReauthenticationMixin
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_member_memberships import MembershipRequestSerializer
from apps.admin_api.views_member_memberships import _admission_context, _makerspace
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces import membership_join_hold as hold
from apps.makerspaces.guards import require_module
from apps.makerspaces.models import MembershipRequest

TAGS = ["Admin memberships"]


class HoldInputSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=1000)
    until = serializers.DateTimeField(required=False, allow_null=True)


def _request(actor, space, pk):
    return get_object_or_404(rbac.scope_by_action(actor, rbac.Action.MANAGE_MEMBERS,
                                                  MembershipRequest.objects.filter(makerspace=space)), pk=pk)


class JoinRequestHoldView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Put a pending join request on hold",
                   description="From requested, awaiting_vouches or accepted_awaiting_form, behind "
                               "membership.hold_requests. The applicant reads the note; an optional `until` (within "
                               "a year) resumes the request automatically. Held requests do not expire. "
                               "Audited as membership.request_held.",
                   request=HoldInputSerializer, responses={200: MembershipRequestSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        space = staff_space(request.user, makerspace_id, "hold_requests")
        row = _request(request.user, space, pk)
        data = HoldInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = hold.hold_request(request.user, row, data.validated_data["note"], data.validated_data.get("until"))
        return Response(MembershipRequestSerializer(row, context=_admission_context(request.user, [row])).data)


class JoinRequestUnholdView(RecentReauthenticationMixin, APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=TAGS, summary="Resume a held join request", request=None,
                   description="Puts the request back in the state it was held from and restarts its expiry (or "
                               "form deadline). Stays available when membership.hold_requests is switched off. "
                               "Audited as membership.request_unheld.",
                   responses={200: MembershipRequestSerializer, **ERRORS})
    def post(self, request, makerspace_id, pk):
        space = _makerspace(request.user, makerspace_id)
        require_module(space, "membership")
        row = hold.unhold_request(request.user, _request(request.user, space, pk))
        return Response(MembershipRequestSerializer(row, context=_admission_context(request.user, [row])).data)
