from hashlib import sha256

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.hardware_requests import workflow
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.models import HardwareRequest
from apps.makerspaces.guards import require_feature, require_module
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from .renewal_workflow import scope_member_renewal


class LoanRenewalSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    return_due_at = serializers.DateTimeField()
    renewal_count = serializers.IntegerField()


class EmptyRenewalSerializer(serializers.Serializer):
    """A renewal takes no input: the policy decides the new due date, so any field is refused (decision 1231)."""

    def to_internal_value(self, data):
        value = super().to_internal_value(data)
        if data:
            raise serializers.ValidationError({field: gettext("Unexpected field.") for field in data})
        return value


class MemberLoanRenewView(APIView):
    permission_classes = [IsAuthenticated]
    staff = False

    @extend_schema(tags=["Loans"], summary="Extend an issued loan within its policy",
                   parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER,
                                                description="Repeat the key to return the result of the same renewal.")],
                   request=EmptyRenewalSerializer, responses={
                       200: LoanRenewalSerializer, 400: ErrorSerializer,
                       401: ErrorSerializer, 403: ErrorSerializer, 404: ErrorSerializer,
                   })
    def post(self, request, makerspace_id, pk):
        if self.staff:
            from apps.admin_api.permissions import gate_local_action
            # 593(1)/733: staff standing without ACCEPT_REQUEST is 403 (the module's 404 answers first, 673); no standing is 404.
            gate_local_action(request.user, rbac.Action.ACCEPT_REQUEST, Makerspace.objects.all(), field="pk",
                              before=lambda space_id: require_module(space_id, "request_workflow"), pk=makerspace_id)
            spaces = rbac.scope_by_action(request.user, rbac.Action.ACCEPT_REQUEST, Makerspace.objects.all(), field="pk")
            rows = rbac.scope_by_action(request.user, rbac.Action.ACCEPT_REQUEST, HardwareRequest.objects.all())
            makerspace = get_object_or_404(spaces, pk=makerspace_id)
        else:
            makerspace = get_object_or_404(servable_queryset(), pk=makerspace_id)
            # Decision 677: conceal loans from non-owners before checking account eligibility.
            get_object_or_404(HardwareRequest.objects.only("pk"), pk=pk, makerspace=makerspace, requester=request.user)
            rows = scope_member_renewal(request.user, makerspace)
        loan = get_object_or_404(rows, pk=pk, makerspace=makerspace)
        require_module(makerspace, "request_workflow")
        if not self.staff:  # membership module, or the account-only switch (dec 221a)
            from apps.hardware_requests.renewal_workflow import require_self_renewal_allowed
            from apps.makerspaces.models_loan_policy import MakerspaceLoanPolicy
            require_self_renewal_allowed(makerspace, MakerspaceLoanPolicy.for_makerspace(makerspace))
        require_feature(makerspace, "loans.renewals")
        EmptyRenewalSerializer(data=request.data).is_valid(raise_exception=True)  # authorize before validate (1169)
        key = request.headers.get("Idempotency-Key", "").strip()
        if len(key) > 64:
            raise serializers.ValidationError({"detail": gettext("The Idempotency-Key is too long."), "code": "idempotency_key_invalid"})
        updated = workflow.renew_loan(request.user, loan, staff=self.staff,
                                      operation=sha256(key.encode()).hexdigest() if key else "")
        return Response(LoanRenewalSerializer(updated).data)


class StaffLoanRenewView(MemberLoanRenewView):
    permission_classes = [IsActiveStaff]
    staff = True
