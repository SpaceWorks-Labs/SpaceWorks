"""A person's own open guest-pass invitations from staff: see them and accept one (decision 2292b)."""
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.schemas_self_service import ACCOUNT_ERRORS as ERRORS
from apps.constants import PRIVATE_NO_STORE
from apps.makerspaces import guest_pass_staff_invites
from apps.makerspaces.serializers_guest_invites import (
    GuestInvitationAcceptSerializer, GuestInvitationSerializer, GuestOfferChangedSerializer,
)
from apps.makerspaces.serializers_guest_passes import HolderPassSerializer
from apps.makerspaces.views_guest_passes import MEMBER_TAG, _space


class MyGuestInvitationsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Guest passes this space offers you",
                   description="Open invitations staff sent to the e-mail address your account has confirmed. "
                               "One that can no longer be accepted is left out. The space learns who you are only when you accept. Needs membership.guest_passes.",
                   responses={200: GuestInvitationSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id):
        space = _space(request.user, makerspace_id)
        rows = guest_pass_staff_invites.for_guest(request.user, space)
        return Response(GuestInvitationSerializer(rows, many=True).data, headers={"Cache-Control": PRIVATE_NO_STORE})


class MyGuestInvitationAcceptView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(tags=[MEMBER_TAG], summary="Accept a guest pass staff offer you",
                   description="Creates the pass. For a day pass with a price the amount is then owed. 404 "
                               "invitation_closed when it was taken back, used or is over. Send the price and pass name you "
                               "showed: 409 offer_changed, with the present offer, when they are no longer true. Audited.",
                   request=GuestInvitationAcceptSerializer,
                   responses={200: HolderPassSerializer, **ERRORS, 409: OpenApiResponse(
                       response=GuestOfferChangedSerializer, description="The offer changed since it was read.")})
    def post(self, request, makerspace_id, invitation_id):
        space = _space(request.user, makerspace_id)
        data = GuestInvitationAcceptSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = guest_pass_staff_invites.accept(request.user, space, invitation_id, **data.validated_data)
        return Response(HolderPassSerializer(row).data, headers={"Cache-Control": PRIVATE_NO_STORE})
