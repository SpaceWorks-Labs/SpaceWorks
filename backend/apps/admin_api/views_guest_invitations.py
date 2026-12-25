"""The desk's open guest-pass invitations by e-mail address (decision 2292b): list them, take one back.

`invited` is the one neutral answer for an address nobody here is tied to, with or without an account.
"""
from django.http import Http404
from django.utils.translation import gettext_lazy
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.views_membership_l4_common import staff_space
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces import guest_pass_staff_invites
from apps.makerspaces.serializers_guest_invites import StaffInvitationSerializer, StaffInvitedSerializer

TAG = "Admin guest passes"
_INVITED = gettext_lazy("Nobody at this space uses that address, so it is invited. The person signs in with it, opens their "
                        "guest passes here and accepts; then the pass is listed with their name.")


def invited(actor, space, address, **offer):
    row = guest_pass_staff_invites.invite(actor, space, address, **offer)
    return Response(StaffInvitedSerializer({"detail": _INVITED, "invitation": row}).data, status=status.HTTP_202_ACCEPTED)


class GuestInvitationListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="List open guest-pass invitations",
                   description="Requires manage_members and membership.guest_passes. The newest 100 addresses staff or members "
                               "typed whose guest has not accepted or taken part yet. Nothing says whether an address has an account. An "
                               "address is deleted when its day ends.",
                   responses={200: StaffInvitationSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = staff_space(request.user, makerspace_id, "guest_passes")
        return Response(StaffInvitationSerializer(
            guest_pass_staff_invites.listed(request.user, space).order_by("-pk")[:100], many=True).data)


class GuestInvitationWithdrawView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=[TAG], summary="Take a guest-pass invitation back",
                   description="Requires manage_members. 404 once it was accepted, taken back or is over. Audited.",
                   request=None, responses={204: None, **ERRORS})
    def post(self, request, makerspace_id, invitation_id):
        space = staff_space(request.user, makerspace_id, "guest_passes")
        if not guest_pass_staff_invites.withdraw(request.user, space, invitation_id):
            raise Http404()
        return Response(status=status.HTTP_204_NO_CONTENT)
