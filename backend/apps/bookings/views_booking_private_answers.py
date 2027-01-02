"""The sensitive answers of one booking, for staff who read this space's finance (decision 2329)."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.audit.services import record
from apps.core.lock_order import makerspace_write_boundary
from apps.forms_schema.serializers import PrivateAnswerSerializer
from apps.makerspaces.guards import require_module
from apps.makerspaces.member_unit_scope import require_user_in_scope
from apps.payments.event_payouts.authority import authorize
from apps.payments.event_payouts.http import PrivateView
from apps.payments.event_payouts.serializers import ERRORS
from apps.tenant_migration.gate_runtime import assert_write_allowed

from .answer_disclosure import sensitive_answers
from .models import Booking


class BookingPrivateAnswersSerializer(serializers.Serializer):
    booking_id = serializers.IntegerField()
    answers = PrivateAnswerSerializer(many=True)


class BookingPrivateAnswersView(PrivateView):
    @extend_schema(tags=["Admin bookings"], summary="Read the sensitive answers of one booking",
                   description="Needs view_finance in the booking's space and the person inside the caller's unit scope. "
                               "Every read is audited as booking.private_answers_viewed.",
                   request=None, responses={200: BookingPrivateAnswersSerializer, **ERRORS})
    def get(self, request, pk):
        booking = get_object_or_404(Booking.objects.select_related("space__makerspace"), pk=pk)
        space = booking.space.makerspace
        authorize(request, space)
        assert_write_allowed(space.pk)
        require_module(space, "bookings")
        require_user_in_scope(request.user, space.pk, booking.member_id, rbac.Action.VIEW_FINANCE)
        require_pii_access(request.user, space.pk)
        answers = sensitive_answers(booking)
        with makerspace_write_boundary((space.pk,), role="write", pii_tenants=()):
            record(request.user, "booking.private_answers_viewed", makerspace=space, target=booking,
                   meta={"count": len(answers)})
        return Response(BookingPrivateAnswersSerializer({"booking_id": booking.pk, "answers": answers}).data)
