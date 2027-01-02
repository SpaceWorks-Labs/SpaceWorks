"""Staff send a walk-in the link to make their own account (decision 2136, persona-fx-borrowers F7)."""

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.walk_in_account_link import send
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces.models import Makerspace

#: Either action reaches the walk-in: the member roster (manage_members) or the desk that named them (issue_direct_loan).
ACTIONS = (rbac.Action.MANAGE_MEMBERS, rbac.Action.ISSUE_DIRECT_LOAN)


class WalkInAccountLinkSerializer(serializers.Serializer):
    user_id = serializers.IntegerField()
    account_link_sent = serializers.BooleanField(help_text="False when mail could not go out; the sending still counts.")


def _space_and_action(user, makerspace_id):
    if getattr(user, "access_status", None) != user.AccessStatus.ACTIVE or getattr(user, "must_change_password", False):
        raise PermissionDenied()
    action = next((action for action in ACTIONS if rbac.can(user, action, makerspace_id)), None)
    if action is None:  # staff of the space get 403, everyone else the same 404 as a space that does not exist
        gate_local_action(user, ACTIONS[0], Makerspace.objects.all(), field="id", pk=makerspace_id)
        raise PermissionDenied()
    return get_object_or_404(rbac.scope_by_action(user, action, Makerspace.objects.all(), field="id"), pk=makerspace_id), action


class WalkInAccountLinkView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "member_claim_issue"

    @extend_schema(
        tags=["Admin memberships"], summary="Send a walk-in the link to make their own account", request=None,
        description="For a walk-in of this space, a member or a guest-pass holder, with an active record and an e-mail address (409 "
                    "`account_link_not_possible` otherwise; 409 `account_link_password_off` while password sign-in is off). "
                    "Mails a single-use link for 72 hours; choosing the password there makes the same person record an "
                    "account. Every earlier link ends. At most five a day per person (429 `account_link_limit`). The "
                    "answer never says whether the address has an account. Needs manage_members or issue_direct_loan; "
                    "a person outside the actor's unit or group scope is 404, and a "
                    "guest-pass holder is 404 for staff limited to a unit or group. Audited as member.walk_in_account_link_sent.",
        responses={200: WalkInAccountLinkSerializer, **ERRORS},
    )
    def post(self, request, makerspace_id, user_id):
        makerspace, action = _space_and_action(request.user, makerspace_id)
        user, sent = send(request.user, makerspace, user_id, action)
        return Response({"user_id": user.pk, "account_link_sent": sent})
