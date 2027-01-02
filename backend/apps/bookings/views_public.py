from django.utils.translation import gettext
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from collections.abc import Mapping
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.generics import ListAPIView
from rest_framework.views import APIView

from apps.apiclients.throttling import ClientTierRateThrottle
from apps.bookings import services_bookings
from apps.bookings.models import BookableSpace, Booking
from apps.bookings.services_schedule import confirmed_occupancy, occupied_window, published_open_intervals
from apps.bookings.serializers_public import (
    PublicBookableSpaceSerializer,
    PublicBookingInputSerializer,
    PublicBookingResponseSerializer,
    PublicSpaceAvailabilityQuerySerializer,
    PublicSpaceAvailabilitySerializer,
    public_booking_row_id,
)
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey
from apps.makerspaces.guards import require_module_for_servable
from apps.makerspaces.account_profile_minors import minors_without_consent
from apps.makerspaces.lookup import get_public_makerspace
from apps.bookings.access import require_booking_account
from .website_visibility import public_spaces as _public_spaces
from apps.constants import PRIVATE_NO_STORE


LOOSE_ERROR_SCHEMA = {'type': 'object', 'additionalProperties': {}}

PUBLIC_BOOKING_ERRORS = {
    400: OpenApiResponse(LOOSE_ERROR_SCHEMA, description='Invalid request.'),
    404: OpenApiResponse(LOOSE_ERROR_SCHEMA, description='Space not found.'),
    429: OpenApiResponse(LOOSE_ERROR_SCHEMA, description='Rate limit exceeded.'),
}
PUBLIC_BOOKING_SUBMISSION_ERRORS = {
    **PUBLIC_BOOKING_ERRORS,
    401: OpenApiResponse(ErrorSerializer, description='Authentication is required.'),
    403: OpenApiResponse(ErrorSerializer, description='Active account and any existing membership waiver acceptance are required.'),
    409: OpenApiResponse(ErrorSerializer, description='Booking conflict.'),
    423: OpenApiResponse(ErrorSerializer, description='Tenant frozen for migration.'),
    503: OpenApiResponse(ErrorSerializer, description='Tenant write gate unavailable.'),
}


class PublicBookableSpaceListView(ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = 'public_read'
    serializer_class = PublicBookableSpaceSerializer

    @extend_schema(
        summary="List public bookable spaces",
        tags=['Public bookings'],
        description='List published bookable spaces, in pages of 24.',
        auth=[],
        request=None,
        responses={
            200: PublicBookableSpaceSerializer(many=True),
            **PUBLIC_BOOKING_ERRORS,
        },
    )
    def get(self, request, makerspace_slug):
        makerspace = get_public_makerspace(makerspace_slug)
        require_module_for_servable(makerspace, 'bookings')
        spaces = _public_spaces(makerspace).select_related('makerspace').order_by('name', 'id').prefetch_related('photos')
        page = self.paginate_queryset(spaces)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class PublicSpaceAvailabilityView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = 'public_read'

    @extend_schema(
        summary="Get a public space's availability",
        tags=['Public bookings'],
        auth=[],
        request=None,
        parameters=[PublicSpaceAvailabilityQuerySerializer],
        responses={
            200: PublicSpaceAvailabilitySerializer,
            **PUBLIC_BOOKING_ERRORS,
        },
    )
    def get(self, request, makerspace_slug, public_token):
        makerspace = get_public_makerspace(makerspace_slug)
        require_module_for_servable(makerspace, 'bookings')
        space = get_object_or_404(
            _public_spaces(makerspace),
            public_token=public_token,
        )
        query = PublicSpaceAvailabilityQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        starts_at = query.validated_data['starts_at']
        ends_at = query.validated_data['ends_at']

        availability = None
        if space.show_public_availability:
            # Busy windows contain occupancy only; cleanup settings remain private.
            fields = ['space_id', 'starts_at', 'ends_at', 'status']
            if space.show_public_booker_names:
                fields += ['name', 'member']
            bookings = confirmed_occupancy(space, starts_at, ends_at).only(*fields)
            bookings, withheld = list(bookings), set()
            if space.show_public_booker_names:
                # The room publishing names is not a guardian's consent to name a child.
                withheld = minors_without_consent({row.member_id for row in bookings if row.member_id})
            availability = []
            for booking in bookings:
                # The scoped name accessor needs the tenant from this already-authorized resource.
                booking.space = space
                occupied_start, occupied_end = occupied_window(space, booking.starts_at, booking.ends_at)
                availability.append({
                    'booking_id': public_booking_row_id(booking.pk),
                    'starts_at': occupied_start,
                    'ends_at': occupied_end,
                    # A pending event hold is tentative: it never names its booker, even where
                    # the room publishes booker names (the request is not yet approved).
                    'booker_name': (
                        booking.name
                        if space.show_public_booker_names and booking.status == Booking.Status.CONFIRMED
                        and booking.member_id not in withheld
                        else None
                    ),
                    'tentative': booking.status != Booking.Status.CONFIRMED,
                })

        from .busy_overlay import public_busy_blocks
        payload = {
            'public_token': space.public_token,
            'starts_at': starts_at,
            'ends_at': ends_at,
            'timezone': makerspace.timezone,
            'opening_intervals': published_open_intervals(makerspace, starts_at, ends_at),
            'availability': availability,
            # Closures always show; an outage's bare `unavailable` only where the room publishes
            # its availability (decision 219c).
            'unavailable': public_busy_blocks(space, starts_at, ends_at),
        }
        return Response(PublicSpaceAvailabilitySerializer(payload).data)


from .serializers_confirmation_result import BOOKING_SUBMISSION_RESPONSE


class PublicBookingSubmissionView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ClientTierRateThrottle]
    throttle_scope = 'booking_submit'

    @extend_schema(
        summary="Request a booking",
        tags=['Public bookings'],
        request=PublicBookingInputSerializer,
        parameters=[IDEMPOTENCY_HEADER],
        responses={
            201: BOOKING_SUBMISSION_RESPONSE,
            **PUBLIC_BOOKING_SUBMISSION_ERRORS,
        },
    )
    def post(self, request, makerspace_slug, public_token):
        makerspace = get_public_makerspace(makerspace_slug)
        require_module_for_servable(makerspace, 'bookings')
        space = get_object_or_404(
            _public_spaces(makerspace),
            public_token=public_token,
        )
        require_booking_account(request.user, makerspace)

        if not isinstance(request.data, Mapping):
            raise serializers.ValidationError({'non_field_errors': [gettext('Expected an object.')]})
        website = request.data.get('website')
        if website and str(website).strip():
            expected_status = (
                Booking.Status.CONFIRMED
                if space.approval_mode == BookableSpace.ApprovalMode.INSTANT
                else Booking.Status.PENDING
            )
            return Response(
                {'status': expected_status},
                status=status.HTTP_201_CREATED,
            )

        serializer = PublicBookingInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from apps.payments.pricing.submit_guard import check_submitted_digest  # L15 (A8): 409 price_changed
        values = dict(serializer.validated_data)
        submission = SubmissionKey.parse(request.headers.get("Idempotency-Key"), actor=request.user,
                                         operation="booking.public", payload={
                                             **values, "quote_digest": str(request.data.get("quote_digest") or ""),
                                         })
        event_id = values.pop('event_id', None)

        def check_price(locked):
            check_submitted_digest(request, locked.makerspace, "bookings", locked, {
                "starts_at": values["starts_at"], "ends_at": values["ends_at"],
            })

        with transaction.atomic():
            booking = services_bookings.create_booking(
                space,
                member=request.user,
                actor=request.user, submission=submission, event_id=event_id, check_price=check_price,
                **values,
            )
            if not getattr(booking, "_submission_replayed", False):
                from apps.machines import event_use
                event_use.attach(booking, event_id, actor=request.user)
        return Response(
            PublicBookingResponseSerializer(booking).data,
            status=status.HTTP_201_CREATED,
            headers={"Cache-Control": PRIVATE_NO_STORE, "Referrer-Policy": "no-referrer"},
        )
