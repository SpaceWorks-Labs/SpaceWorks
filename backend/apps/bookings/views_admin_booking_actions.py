from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.admin_api.permissions import IsActiveStaff
from apps.bookings.serializers_admin import (
    BookingAdminSerializer,
    EmptyActionSerializer,
)
from apps.admin_api.serializers_payment_summary import scoped_payment_context
from apps.bookings import services
from apps.bookings.services_decisions import BookingDecisionSerializer, BookingRejectSerializer
from apps.bookings.models import Booking
from apps.hardware_requests.view_helpers import (
    ERROR_400,
    ERROR_401,
    ERROR_403,
    ERROR_404,
)
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.payments.models import Payment


BOOKING_409 = OpenApiResponse(ErrorSerializer, description=(
    "Typed refusal; `code` is one of `booking_status_conflict`, `booking_ended`, `booking_not_ended`, "
    "`space_inactive`, `arrival_recorded`, `arrival_window_closed`, `arrival_not_reversible`, "
    "`reschedule_cutoff_passed`, `reschedule_before_cutoff`, `cancel_cutoff_passed`, `booking_terminal`, "
    "`booking_space_mismatch`, or the generic `invalid_transition`."))

SCOPED_ERROR_RESPONSES = {
    401: ERROR_401,
    403: ERROR_403,
    404: ERROR_404,
}
VALIDATED_ERROR_RESPONSES = {
    400: ERROR_400,
    **SCOPED_ERROR_RESPONSES,
}


class _BookingPagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = 'page_size'
    max_page_size = 500


def _manageable_booking(actor, pk):
    from .booking_authority import visible_spaces, require
    booking = get_object_or_404(
        Booking.objects.select_related("space__makerspace").filter(
            space_id__in=visible_spaces(actor).values("pk")), pk=pk,
    )
    require(actor, booking.space, "manage_reservations")
    return booking


class _BookingActionView(APIView):
    permission_classes = [IsActiveStaff]
    operation = None
    body = EmptyActionSerializer

    def execute(self, request, pk):
        booking = _manageable_booking(request.user, pk)
        serializer = self.body(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = self.operation(booking, actor=request.user, **serializer.validated_data)
        context = scoped_payment_context(
            request.user,
            rbac.Action.MANAGE_BOOKINGS,
            Payment.SubjectType.BOOKING,
            [booking.pk],
        )
        return Response(BookingAdminSerializer(booking, context=context).data)


class BookingCancelView(_BookingActionView):
    operation = staticmethod(services.cancel_booking)
    body = BookingDecisionSerializer

    @extend_schema(
        tags=['Admin bookings'],
        summary='Cancel a booking (optional reason shown to the requester)',
        request=BookingDecisionSerializer,
        responses={
            200: BookingAdminSerializer,
            **VALIDATED_ERROR_RESPONSES,
            409: BOOKING_409,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        return self.execute(request, pk)


class BookingApproveView(_BookingActionView):
    operation = staticmethod(services.approve_booking)

    @extend_schema(
        tags=['Admin bookings'],
        summary='Approve a pending booking',
        description='Rechecks current booking admission and conflicts before confirming at the original quoted price.',
        request=EmptyActionSerializer,
        responses={
            200: BookingAdminSerializer,
            **VALIDATED_ERROR_RESPONSES,
            403: OpenApiResponse(ErrorSerializer, description=(
                "Staff authority, account standing, waiver, or machine admission refusal, including "
                "`no_machine_access`, `machine_access_expired` and `machine_quiz_required`.")),
            404: OpenApiResponse(ErrorSerializer, description=(
                "Booking hidden or missing, its module is off, or `machines.time_booking` is disabled.")),
            409: OpenApiResponse(ErrorSerializer, description=(
                'Status, booking window, room outage or machine safety conflict. '
                'Machine access and member eligibility refusals are returned as 403.')),
        },
    )
    def post(self, request, pk, *args, **kwargs):
        return self.execute(request, pk)


class BookingRejectView(_BookingActionView):
    operation = staticmethod(services.reject_booking)
    body = BookingRejectSerializer

    @extend_schema(
        tags=['Admin bookings'],
        summary='Reject a pending booking (reason required, shown to the requester)',
        request=BookingRejectSerializer,
        responses={
            200: BookingAdminSerializer,
            **VALIDATED_ERROR_RESPONSES,
            409: BOOKING_409,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        return self.execute(request, pk)


class BookingCompleteView(_BookingActionView):
    operation = staticmethod(services.complete_booking)

    @extend_schema(
        tags=['Admin bookings'],
        summary='Complete a booking',
        request=EmptyActionSerializer,
        responses={
            200: BookingAdminSerializer,
            **VALIDATED_ERROR_RESPONSES,
            409: BOOKING_409,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        return self.execute(request, pk)


class BookingNoShowView(_BookingActionView):
    operation = staticmethod(services.mark_no_show)

    @extend_schema(
        tags=['Admin bookings'],
        summary='Mark a booking as no-show',
        request=EmptyActionSerializer,
        responses={
            200: BookingAdminSerializer,
            **VALIDATED_ERROR_RESPONSES,
            409: BOOKING_409,
        },
    )
    def post(self, request, pk, *args, **kwargs):
        return self.execute(request, pk)
