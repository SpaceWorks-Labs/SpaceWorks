"""Staff creation uses the same locked service and certification gate as self-booking."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.staff_identity import person_q
from apps.accounts import rbac
from apps.accounts.models import User
from apps.admin_api.permissions import IsActiveStaff
from apps.admin_api.serializers_payment_summary import scoped_payment_context
from apps.bookings import services
from apps.machines import event_use
from apps.bookings.serializers_admin import BookingAdminSerializer
from apps.bookings.serializers_staff_booking import (
    BookingEligibleMemberListSerializer, BookingEligibleMemberSerializer,
    StaffSingleBookingInputSerializer,
)
from apps.bookings.views_admin_spaces import manageable_space
from apps.hardware_requests.view_helpers import ERROR_401, ERROR_403, ERROR_404
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER, SubmissionKey
from apps.makerspaces.member_search import person_search_q, search_term
from apps.makerspaces.member_unit_scope import narrow_memberships
from apps.makerspaces.models import MakerspaceMembership
from apps.payments.models import Payment
from apps.presence.guard import require_active_member


ERRORS = {
    400: OpenApiResponse(
        {'type': 'object', 'additionalProperties': {}},
        description='Invalid input or bookings module disabled.',
    ),
    401: ERROR_401, 403: ERROR_403, 404: ERROR_404,
}


def _members(actor, space):
    from .booking_authority import require
    require(actor, space, "manage_reservations")
    rows = MakerspaceMembership.objects.select_related("user").filter(
        person_q("user__"), makerspace_id=space.makerspace_id, status="active", user__is_active=True,
        user__access_status=User.AccessStatus.ACTIVE, user__is_tenant_dump_stub=False,
    )
    # Decision 963: booking on behalf is limited to the members inside a unit/grouping-limited staff member's scope.
    return narrow_memberships(rows, actor, space.makerspace_id, rbac.Action.MANAGE_BOOKINGS)


class StaffBookingCreateMixin:
    @extend_schema(
        tags=['Admin bookings'], summary='Book a space on behalf of an active member',
        request=StaffSingleBookingInputSerializer,
        parameters=[IDEMPOTENCY_HEADER],
        responses={201: BookingAdminSerializer, **ERRORS,
                   409: OpenApiResponse(ErrorSerializer, description='Conflict, or `price_changed`: the '
                                        'confirmed staff price moved; nothing was created.'),
                   423: OpenApiResponse(ErrorSerializer, description='Tenant frozen for migration.'),
                   503: OpenApiResponse(ErrorSerializer, description='Tenant write gate unavailable.')},
    )
    def post(self, request, pk, *args, **kwargs):
        space = manageable_space(request.user, pk, "manage_reservations")
        serializer = StaffSingleBookingInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        submission = SubmissionKey.parse(request.headers.get("Idempotency-Key"), actor=request.user,
                                         operation="booking.staff", payload=values)
        event_id = values.pop('event_id', None)
        with transaction.atomic():
            booking = self._create(request, space, values, event_id, submission)
        context = scoped_payment_context(
            request.user, rbac.Action.MANAGE_BOOKINGS, Payment.SubjectType.BOOKING, [booking.pk],
        )
        return Response(BookingAdminSerializer(booking, context=context).data, status=201)

    def _create(self, request, space, values, event_id, submission=None):
        values.update(submission=submission, event_id=event_id)
        if values.pop('house', False):
            values.pop('certification_override_reason', None)  # no member, so no certification to override
            values.pop('price_confirmation', None)  # a house booking is never priced
            booking = services.create_booking(space, actor=request.user, house=True, **values)
            if not getattr(booking, "_submission_replayed", False):
                event_use.staff_attach(request.user, booking, event_id, house=True)
        else:
            membership = get_object_or_404(_members(request.user, space), user_id=values.pop('member_id'))
            # Booking ahead is allowed; membership, active standing and current waiver remain mandatory.
            require_active_member(membership.user, space.makerspace)
            booking = services.create_booking(space, member=membership.user, actor=request.user, **values)
            if not getattr(booking, "_submission_replayed", False):
                event_use.staff_attach(request.user, booking, event_id)
        return booking


class _MemberPagination(PageNumberPagination):
    page_size = 24


class BookingEligibleMembersView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(
        tags=['Admin bookings'], summary='List active members for staff booking', request=None,
        parameters=[
            OpenApiParameter('q', str, description='Name, e-mail or member number; at least 2 characters.'),
            OpenApiParameter('page', int),
        ],
        responses={200: BookingEligibleMemberListSerializer, **ERRORS},
    )
    def get(self, request, pk):
        space = manageable_space(request.user, pk, "manage_reservations")
        rows = _members(request.user, space)
        term = search_term(request.query_params)
        if term:
            rows = rows.filter(person_search_q(term, 'user__', space.makerspace_id))
        rows = rows.order_by('user__display_name', 'user__username', 'pk')
        paginator = _MemberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(BookingEligibleMemberSerializer(page, many=True).data)
