"""Staff API for server-derived, witnessed membership-waiver evidence."""

from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_any_action
from apps.admin_api.serializers_member_memberships import (
    WitnessWaiverRequestSerializer,
    WitnessWaiverResponseSerializer,
)
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces.models import MakerspaceMembership
from apps.makerspaces.waiver_services import witness_waiver_acceptance

WITNESS_ACTIONS = (rbac.Action.MANAGE_MEMBERS, rbac.Action.MANAGE_MAKERSPACE, rbac.Action.ISSUE_DIRECT_LOAN)


class AdminWitnessWaiverAcceptanceView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        summary="Witness a member's waiver acceptance",
        tags=["Admin memberships"],
        request=WitnessWaiverRequestSerializer,
        responses={200: WitnessWaiverResponseSerializer, **ERRORS},
    )
    def post(self, request, pk):
        # 1169: authorize before the body is read. A missing membership and one in a space the caller has no standing
        # in are the same 404; the service rechecks the same actions under row locks.
        gate_local_any_action(request.user, WITNESS_ACTIONS, MakerspaceMembership.objects.all(), pk=pk)
        serializer = WitnessWaiverRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        membership, waiver = witness_waiver_acceptance(request.user, pk)
        return Response(
            WitnessWaiverResponseSerializer(
                {
                    "membership_id": membership.id,
                    "waiver_id": waiver.id,
                    "waiver_version": waiver.version,
                    "witnessed_at": membership.witnessed_at,
                }
            ).data
        )
