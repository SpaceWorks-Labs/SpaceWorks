"""The sensitive answers of one registration, for staff who read this space's finance (decision 2329)."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.audit.services import record
from apps.core.lock_order import makerspace_write_boundary
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_user_in_scope
from apps.payments.event_payouts.authority import authorize
from apps.tenant_migration.gate_runtime import assert_write_allowed

from .answer_disclosure import sensitive_answers
from .judging.prize_access import admit_finance_read
from .models import EventRegistration
from .staged_forms.http import PrivateView
from .staged_forms.serializers import ERRORS


class PrivateAnswerSerializer(serializers.Serializer):
    id = serializers.CharField()
    label = serializers.CharField()
    type = serializers.CharField()
    value = serializers.JSONField(allow_null=True)
    display_labels = serializers.ListField(child=serializers.CharField(), required=False)
    sensitive = serializers.BooleanField()


class RegistrationPrivateAnswersSerializer(serializers.Serializer):
    registration_id = serializers.IntegerField()
    answers = PrivateAnswerSerializer(many=True)


class EventRegistrationPrivateAnswersView(PrivateView):
    @extend_schema(tags=["Admin events"], summary="Read the sensitive answers of one registration",
                   description="Needs view_finance in the event's space and the person inside the caller's unit scope. "
                               "Every read is audited as event.registration.private_answers_viewed.",
                   request=None, responses={200: RegistrationPrivateAnswersSerializer, **ERRORS})
    def get(self, request, pk):
        registration = get_object_or_404(EventRegistration.objects.select_related("event__makerspace"), pk=pk)
        event = registration.event
        authorize(request, event.makerspace)
        assert_write_allowed(event.makerspace_id)
        require_module(event.makerspace, "events")
        require_user_in_scope(request.user, event.makerspace_id, registration.member_id, rbac.Action.VIEW_FINANCE)
        require_pii_access(request.user, event.makerspace_id)
        admit_finance_read(event, request.user, lambda fresh: authorize(request, fresh.makerspace))
        answers = sensitive_answers(event, registration.custom_answers)
        with makerspace_write_boundary((event.makerspace_id,), role="write", pii_tenants=()):
            record(request.user, "event.registration.private_answers_viewed", makerspace=event.makerspace,
                   target=registration, meta={"event_id": event.pk, "count": len(answers)})
        return Response(RegistrationPrivateAnswersSerializer({"registration_id": registration.pk, "answers": answers}).data)
