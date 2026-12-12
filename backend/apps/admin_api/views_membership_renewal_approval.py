"""Staff approval of a renewal that the plan holds for re-approval (FEAT-RENEWAL)."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView
from rest_framework.response import Response

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff, gate_local_action
from apps.admin_api.serializers_membership_plans import MembershipTermSerializer
from apps.admin_api.views_membership_plans import INVALID, _gated_makerspace, _require_in_scope, _scoped
from apps.admin_api.views_roles import ERRORS
from apps.makerspaces.guards import require_module
from apps.makerspaces.membership_renewal_conditions import approve_renewal
from apps.makerspaces.models import MembershipTerm


class MembershipTermApproveRenewalView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=["Admin memberships"], summary="Approve a held renewal",
        description="Requires manage_members in this makerspace. For a plan with `renewal_requires_approval`: "
                    "stamps the approval so the next renewal sweep may open the successor term (once any "
                    "re-confirmation the plan asks of the member is done). Idempotent; audited as "
                    "membership.renewal_approved.",
        request=None, responses={200: MembershipTermSerializer, 400: INVALID, **ERRORS},
    )
    def post(self, request, pk):
        gate_local_action(request.user, rbac.Action.MANAGE_MEMBERS, MembershipTerm.objects.all(),
                          field="membership__makerspace_id", pk=pk, before=lambda sid: require_module(sid, "membership"))
        term = get_object_or_404(
            _scoped(request.user, MembershipTerm.objects.select_related("membership__makerspace", "plan"),
                    field="membership__makerspace_id"),
            pk=pk,
        )
        _gated_makerspace(request.user, term.membership.makerspace_id)
        _require_in_scope(request.user, term.membership)
        return Response(MembershipTermSerializer(approve_renewal(request.user, term)).data)
