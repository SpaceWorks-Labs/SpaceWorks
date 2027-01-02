"""Authenticated booking history/cancellation; identity never matches contact text."""

from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.bookings.constants import LIVE_BOOKING_STATUSES
from apps.bookings.event_labels import event_labels
from apps.bookings.models import Booking
from apps.bookings.models_departure import BookingDepartureEvent
from apps.bookings.serializers_member import (
    MemberBookingCancelSerializer, MemberBookingFilterSerializer, MemberBookingListSerializer,
    MemberBookingSerializer,
)
from apps.bookings.serializers_reschedule import BookingRescheduleSerializer
from apps.bookings.services_bookings import cancel_booking
from apps.bookings.services_reschedule import reschedule_booking
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module_for_servable
from apps.makerspaces.lookup import get_public_makerspace
from apps.makerspaces.platform import feature_enabled
from apps.presence.guard import require_active_account


ERRORS = {
    400: OpenApiResponse({'type': 'object', 'additionalProperties': {}}, description='Invalid request or bookings disabled.'),
    401: OpenApiResponse(ErrorSerializer, description='Sign-in required.'),
    403: OpenApiResponse(ErrorSerializer, description='Active account required.'),
    404: OpenApiResponse(ErrorSerializer, description='Makerspace or own booking not found.'),
    429: OpenApiResponse(ErrorSerializer, description='Rate limit exceeded.'),
}


def own_bookings(request, slug):
    makerspace = get_public_makerspace(slug)
    require_module_for_servable(makerspace, 'bookings')
    require_active_account(request.user, makerspace)
    return _owner_rows(request.user, makerspace)


def own_booking(request, slug, token):
    """Resolve private standing before disclosing any booking switch (534)."""
    makerspace = get_public_makerspace(slug)
    require_active_account(request.user, makerspace)
    booking = get_object_or_404(_owner_rows(request.user, makerspace), public_token=token)
    require_module_for_servable(makerspace, 'bookings')
    return booking


def _owner_rows(user, makerspace):
    return rbac.scope_personal_bookings(
        user,
        Booking.objects.select_related('space__makerspace').filter(
            space__makerspace=makerspace, member=user,
        ), makerspace_id=makerspace.pk,
    )


class MemberBookingListView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = 'public_read'

    @extend_schema(summary="List my bookings",
                   tags=['Member bookings'], request=None,
                   parameters=[MemberBookingFilterSerializer, OpenApiParameter('page', int)],
                   responses={200: MemberBookingListSerializer, **ERRORS})
    def get(self, request, makerspace_slug):
        bookings = own_bookings(request, makerspace_slug)
        query = MemberBookingFilterSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        now = timezone.now()
        if query.validated_data['period'] == 'past':
            bookings = bookings.filter(ends_at__lte=now).order_by('-starts_at', '-id')
        else:
            bookings = bookings.filter(ends_at__gt=now).order_by('starts_at', 'id')
        paginator = PageNumberPagination()
        paginator.page_size = 24
        departure = BookingDepartureEvent.objects.filter(booking_id=OuterRef("pk"))
        bookings = bookings.annotate(departure_outcome=Subquery(departure.values("outcome")[:1]))
        rows = paginator.paginate_queryset(bookings, request, view=self)
        context = {"now": now}
        if rows:
            makerspace = rows[0].space.makerspace
            live_ids = [row.pk for row in rows if row.status in LIVE_BOOKING_STATUSES]
            context["event_labels"] = event_labels(request.user, makerspace, live_ids) if live_ids else {}
            context["confirmation_available"] = feature_enabled(makerspace, "bookings.confirmations")
        return paginator.get_paginated_response(
            MemberBookingSerializer(rows, many=True, context=context).data,
        )


class MemberBookingCancelView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = 'booking_submit'

    @extend_schema(summary="Cancel my booking",
                   tags=['Member bookings'],
                   request=MemberBookingCancelSerializer,
                   responses={200: MemberBookingSerializer, **ERRORS,
                              423: OpenApiResponse(ErrorSerializer, description='Tenant frozen for migration.'),
                              503: OpenApiResponse(ErrorSerializer, description='Tenant write gate unavailable.'),
                              409: OpenApiResponse(ErrorSerializer, description='`cancel_cutoff_passed`, `cancel_owner_only`, `booking_status_conflict`, `booking_not_ended` or `arrival_recorded`, '
                                                   'or `booking_hosts_event`: the room is held for an event and the '
                                                   'cancel was not confirmed.')})
    def post(self, request, makerspace_slug, public_token):
        booking = own_booking(request, makerspace_slug, public_token)
        body = MemberBookingCancelSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        cancelled = cancel_booking(booking, actor=request.user, member_cancel=True,
                                   confirm_event_room=body.validated_data['confirm_event_room'])
        return Response(MemberBookingSerializer(cancelled).data)


class MemberBookingRescheduleView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = 'booking_submit'

    @extend_schema(summary="Reschedule my booking",
                   tags=['Member bookings'], request=BookingRescheduleSerializer,
                   responses={200: MemberBookingSerializer, **ERRORS,
                              409: OpenApiResponse(ErrorSerializer, description='`reschedule_cutoff_passed`, `reschedule_before_cutoff`, `arrival_recorded`, `booking_terminal`, `member_revoked`, `reschedule_owner_only` or a slot conflict; `price_changed` when the new time changes the price: '
                                                   'with `confirmation`, send its `price_confirmation` back; without it, the booking is paid or being paid and staff must move it.'),
                              423: OpenApiResponse(ErrorSerializer, description='Tenant frozen.'),
                              503: OpenApiResponse(ErrorSerializer, description='Tenant gate unavailable.')})
    def post(self, request, makerspace_slug, public_token):
        booking = own_booking(request, makerspace_slug, public_token)
        serializer = BookingRescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        moved = reschedule_booking(booking, actor=request.user, **serializer.validated_data)
        return Response(MemberBookingSerializer(moved).data)
