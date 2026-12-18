"""Cross-space Requests queue, booking Issues list/resolve, and staff/member departure records."""

from django.http import Http404
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import rbac
from apps.accounts.bare_lookup import get_or_bare_404
from apps.admin_api.permissions import IsActiveStaff, deny_local
from apps.admin_api.serializers_payment_summary import scoped_payment_context
from apps.apiclients.throttling import MemberPrincipalRateThrottle
from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.models import Makerspace
from apps.payments.models import Payment

from .queue_filters import queue_search, queue_status_counts, queue_window

from . import booking_authority
from .models import Booking
from .models_departure import BookingIssue, DepartureSource
from .serializers_admin import BookingAdminSerializer
from .serializers_admin_actions import BookingQueuePageSerializer
from .serializers_arrival import BookingArrivalSerializer
from .serializers_departure import (
    BookingIssueFilterSerializer, BookingIssuePageSerializer, BookingIssueSerializer,
    BookingQueueFilterSerializer, DepartureInputSerializer, IssueResolveSerializer,
)
from .serializers_member import MemberBookingSerializer
from .serializers_reservation import with_admin_booking_details
from .services_departure import record_departure, resolve_issue, staff_may_record

ERRORS = {code: OpenApiResponse(ErrorSerializer, description=label) for code, label in (
    (400, "Invalid filter or body, or bookings disabled."), (401, "Sign in required."),
    (403, "No booking authority here."), (404, "Unknown or out-of-scope booking."),
    (409, "The booking is not in a state that allows this."), (423, "Tenant frozen."),
    (503, "Tenant write gate unavailable."),
)}


class _Page(PageNumberPagination):
    page_size = 24


def _reservation_spaces(actor, makerspace_id):
    makerspace = get_or_bare_404(Makerspace.objects.all(), pk=makerspace_id)
    spaces = booking_authority.spaces_for(actor, "manage_reservations").filter(makerspace=makerspace)
    # A Booking Manager of a makerspace with no spaces yet gets an empty queue, not a 403;
    # only an actor with neither tenant booking authority nor a space grant here is refused.
    if not rbac.can(actor, rbac.Action.MANAGE_BOOKINGS, makerspace.pk) and not spaces.exists():
        deny_local(actor, makerspace.pk, before=lambda _: require_module(makerspace, "bookings"))
    require_module(makerspace, "bookings")
    return spaces


def _paged(view, request, queryset, serializer, extra=None, context=None):
    paginator = _Page()
    page = paginator.paginate_queryset(queryset, request, view=view)
    return Response({"count": paginator.page.paginator.count, **(extra or {}),
                     "next": paginator.get_next_link(), "previous": paginator.get_previous_link(),
                     "results": serializer(page, many=True, context=context(page) if context else {}).data})


class BookingQueueView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin bookings"], summary="Requests queue across every space this actor manages reservations for",
                   parameters=[BookingQueueFilterSerializer], responses={200: BookingQueuePageSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        spaces = _reservation_spaces(request.user, makerspace_id)
        filters = BookingQueueFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        data = filters.validated_data
        rows = Booking.objects.filter(space__in=spaces)
        if data.get("space"):
            rows = rows.filter(space_id=data["space"])
        rows = queue_window(rows, makerspace_id, data.get("window"))
        rows = queue_search(rows, data.get("q", ""), include_email=rbac.can(
            request.user, rbac.Action.MANAGE_MEMBERS, makerspace_id))
        counts = queue_status_counts(rows)
        if data["status"] != "all":
            rows = rows.filter(status=data["status"])
        rows = with_admin_booking_details(rows.order_by(data["ordering"], "id"))
        return _paged(self, request, rows, BookingAdminSerializer, extra={"status_counts": counts},
                      context=lambda page: scoped_payment_context(
                          request.user, rbac.Action.MANAGE_BOOKINGS, Payment.SubjectType.BOOKING, [row.pk for row in page]))


class BookingIssueListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin bookings"], summary="Issues raised at check-out (damaged, left early, something wrong)",
                   parameters=[BookingIssueFilterSerializer], responses={200: BookingIssuePageSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        spaces = _reservation_spaces(request.user, makerspace_id)
        filters = BookingIssueFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        data = filters.validated_data
        rows = BookingIssue.objects.filter(booking__space__in=spaces).select_related("booking__space", "departure")
        if data.get("space"):
            rows = rows.filter(booking__space_id=data["space"])
        open_count = rows.filter(resolved_at__isnull=True).count()
        if data["status"] != "all":
            rows = rows.filter(resolved_at__isnull=data["status"] == "open")
        return _paged(self, request, rows, BookingIssueSerializer, extra={"open_count": open_count})


class BookingIssueResolveView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin bookings"], summary="Resolve a booking issue", request=IssueResolveSerializer,
                   description="Records one resolution and queues an optional private confirmation for the booking owner and current authorized room staff. Repeating a resolution creates no new notice. Resolution notes remain on the protected booking record.",
                   responses={200: BookingIssueSerializer, **ERRORS})
    def post(self, request, pk):
        visible = booking_authority.spaces_for(request.user, "manage_reservations")
        issue = BookingIssue.objects.select_related("booking__space").filter(pk=pk).first()
        if issue is None:
            raise Http404
        if not visible.filter(pk=issue.booking.space_id).exists():
            # 593(1)/733: staff standing in the issue's space without reservation authority is 403; no standing is 404.
            def _module_first(_space_id):  # 673: the module's not_found answers before the 403 (pinned by the switch matrix)
                if not module_enabled(issue.booking.space.makerspace, "bookings"):
                    raise Http404

            deny_local(request.user, issue.booking.space.makerspace_id, before=_module_first)
        body = IssueResolveSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        resolved = resolve_issue(issue, actor=request.user, note=body.validated_data["note"])
        return Response(BookingIssueSerializer(resolved).data)


class BookingDepartView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin bookings"], summary="Record how a booking went when the booker leaves (staff)",
                   request=DepartureInputSerializer, responses={200: BookingArrivalSerializer, **ERRORS})
    def post(self, request, pk, booking_id):
        from .arrival_projection import arrival_data
        from .confirmation_access import private_response
        space = booking_authority.get_space(request.user, pk, "view")
        if not staff_may_record(request.user, space):
            raise PermissionDenied()
        candidate = get_object_or_404(Booking.objects.filter(space=space), pk=booking_id)
        body = DepartureInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        booking = record_departure(candidate, actor=request.user, source=DepartureSource.STAFF, **body.validated_data)
        return private_response(Response(BookingArrivalSerializer(arrival_data(booking)).data))


class MemberBookingCheckoutView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [MemberPrincipalRateThrottle]
    throttle_scope = "booking_submit"

    @extend_schema(tags=["Member bookings"], summary="Check out of my booking with a leave remark",
                   request=DepartureInputSerializer, responses={200: MemberBookingSerializer, **ERRORS})
    def post(self, request, makerspace_slug, public_token):
        from .views_member import own_booking
        booking = own_booking(request, makerspace_slug, public_token)
        body = DepartureInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        booking = record_departure(booking, actor=request.user, source=DepartureSource.MEMBER, **body.validated_data)
        return Response(MemberBookingSerializer(booking).data)
