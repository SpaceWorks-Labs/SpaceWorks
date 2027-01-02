"""The sensitive answers of one membership application, for staff who read this space's finance (decision 2329)."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.audit.services import record
from apps.core.lock_order import makerspace_write_boundary
from apps.forms_schema.serializers import PrivateAnswerSerializer
from apps.makerspaces.member_unit_scope import require_request_in_scope
from apps.makerspaces.membership_answer_disclosure import sensitive_answers
from apps.makerspaces.membership_gating import require_module_for_request
from apps.makerspaces.models import MembershipRequest
from apps.payments.event_payouts.authority import authorize
from apps.payments.event_payouts.http import PrivateView
from apps.payments.event_payouts.serializers import ERRORS
from apps.tenant_migration.gate_runtime import assert_write_allowed


class MembershipRequestPrivateAnswersSerializer(serializers.Serializer):
    request_id = serializers.IntegerField()
    answers = PrivateAnswerSerializer(many=True)


class AdminRequestPrivateAnswersView(PrivateView):
    @extend_schema(tags=["Admin memberships"], summary="Read the sensitive answers of one membership application",
                   description="Needs view_finance in this makerspace and the request inside the caller's unit scope. "
                               "Every read is audited as membership.private_answers_viewed.",
                   request=None, responses={200: MembershipRequestPrivateAnswersSerializer, **ERRORS})
    def get(self, request, pk):
        item = get_object_or_404(MembershipRequest.objects.select_related("makerspace"), pk=pk)
        space = item.makerspace
        authorize(request, space)
        assert_write_allowed(space.pk)
        require_module_for_request(space, item)
        require_request_in_scope(request.user, item, rbac.Action.VIEW_FINANCE)
        require_pii_access(request.user, space.pk)
        answers = sensitive_answers(item)
        with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
            record(request.user, "membership.private_answers_viewed", makerspace=space, target=item,
                   meta={"count": len(answers)})
        return Response(MembershipRequestPrivateAnswersSerializer({"request_id": item.pk, "answers": answers}).data)
