"""Member ticket orders (release 2 L6, G27/G28): quote, place, list, attendees, chase, cancel."""

from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module_for_servable
from apps.makerspaces.models import Makerspace
from apps.makerspaces.servability import servable_queryset
from apps.makerspaces.platform import module_enabled
from apps.makerspaces.space_relation_rows import hide_unless_offered
from apps.tenant_migration import late_write_gate

from .models import Event, EventOrder, EventSeries
from .serializers_admin import EmptyActionSerializer
from .serializers_ticketing_orders import (
    AttendeeAssignmentSerializer, ClaimResultSerializer, OrderChaseSerializer, OrderListSerializer, OrderPlacedSerializer,
    OrderQuoteResponseSerializer, OrderRequestSerializer, OrderSerializer, TicketClaimInputSerializer,
)
from .website_visibility import public_q

ERRORS = {code: OpenApiResponse(ErrorSerializer, description=text) for code, text in (
    (400, "Invalid body, or an order rule (`order_limit`, `amount_below_minimum`, `invalid_amount_precision`)."),
    (401, "Sign in first."), (403, "This account cannot buy here."),
    (404, "Event, order or code not found (`access_code_invalid`), or the feature is turned off (`feature_disabled`)."),
    (409, "`sold_out`, `hold_expired`, `price_changed`, `already_registered` or `order_not_payable`."),
    (423, "The space is frozen for a move."),
)}


def has_public_sale(makerspace_id):
    """Something here anybody with the link may book. Both are always asked, by number: it costs the same everywhere."""
    found = [Event.objects.filter(public_q(), makerspace_id=makerspace_id, status=Event.Status.PUBLISHED).exists(),
             EventSeries.objects.filter(makerspace_id=makerspace_id, is_public=True).exists()]
    return any(found)


def sells_in_public(space, public_sale):
    """Anybody may ask for tickets here: a public site, or a public sale (``has_public_sale``)."""
    return module_enabled(space, "events") and (space.public_site_enabled or public_sale)


class MemberOrderView(APIView):
    permission_classes = [IsAuthenticated]
    # DRF's own scoped throttle (rate in settings), so the claim-route guard has no custom hook to review.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "event_orders"

    def space(self, makerspace_id):
        space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
        require_module_for_servable(space, "events")
        return space

    def shop(self, makerspace_id):
        user = self.request.user
        public_sale = has_public_sale(makerspace_id)  # before the space is looked at, so that a missing one asks it too
        # A paused space offers a stranger nothing to price: they get the relation question a missing one gets.
        open_here = not late_write_gate.pending(self.request) or late_write_gate.takes_writes(makerspace_id)
        hide_unless_offered(user, makerspace_id, lambda space: open_here and sells_in_public(space, public_sale),
                            EventOrder.objects.filter(makerspace_id=makerspace_id, buyer=user))
        late_write_gate.enter(self.request)
        return self.space(makerspace_id)

    def event(self, makerspace_id, event_id):
        space = self.shop(makerspace_id)
        return get_object_or_404(Event.objects.select_related("makerspace"), public_q(),
                                 pk=event_id, makerspace=space, status=Event.Status.PUBLISHED)  # an offline page sells nothing

    def order(self, request, makerspace_id, order_id, *, seat_id=None):
        space = get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=makerspace_id)
        order = get_object_or_404(EventOrder.objects.select_related("event", "series", "makerspace"),
                                 pk=order_id, makerspace=space, buyer=request.user)
        if seat_id is not None:
            get_object_or_404(order.seats.only("pk", "order_id", "makerspace_id"),
                              pk=seat_id, makerspace=space)
        require_module_for_servable(space, "events")
        return order


def project_order(order, *, request):
    """R26 finding 3: seats carry private attendee addresses.

    Each order is projected inside its own FRESH read admission - the buyer's
    standing and the live owning switches - held around the whole serializer
    evaluation. A write's grant is never reused for its response: the write
    boundary revokes it before commit, and this admits again afterwards.
    """
    from .services_write_boundary import read_boundary
    target = order.series if order.series_id else order.event

    def standing(fresh):
        get_object_or_404(servable_queryset(Makerspace.objects.all()), pk=order.makerspace_id)
        get_object_or_404(EventOrder.objects.only("pk"), pk=order.pk, makerspace_id=order.makerspace_id,
                          buyer_id=request.user.pk)
    with read_boundary(target, actor=request.user, command="views_ticketing_orders.project_order",
                       revalidate=standing, context={"owner_member_id": request.user.pk,
                           "read_subject": ("order", order.pk, request.user.pk)}):
        return OrderSerializer(order, context={"request": request}).data


def _request(data):
    body = OrderRequestSerializer(data=data)
    body.is_valid(raise_exception=True)
    return dict(body.validated_data)


class MemberOrderQuoteView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Price a basket of tickets and add-ons (no seats held)",
                   request=OrderRequestSerializer, responses={200: OrderQuoteResponseSerializer, **ERRORS})
    def post(self, request, makerspace_id, event_id):
        from apps.payments.pricing.serializers import quote_payload
        from .cancellation_policy import policy_summary
        from .orders_checkout import addons_only, require_orderable
        from .orders_quote import build_quote
        event = self.event(makerspace_id, event_id)
        values = _request(request.data)
        require_orderable(event, request.user, values)
        priced = build_quote(event, request.user, values, addons_only=addons_only(event, request.user, values))
        return Response({"quote": quote_payload(priced.quote), "seats": priced.seats,
                         "promo_saving": (priced.quote.promo or {}).get("saving"), "policy": policy_summary(event)})


class MemberOrderListCreateView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="My ticket orders in this space", request=None,
                   responses={200: OrderListSerializer, **ERRORS})
    def get(self, request, makerspace_id):
        from rest_framework.pagination import PageNumberPagination
        space = self.shop(makerspace_id)
        rows = (EventOrder.objects.filter(makerspace=space, buyer=request.user)
                .select_related("event", "series").prefetch_related("lines", "seats__line"))
        paginator = PageNumberPagination()
        paginator.page_size = 24
        page = paginator.paginate_queryset(rows, request)
        return paginator.get_paginated_response([project_order(order, request=request) for order in page])


class MemberEventOrderCreateView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Place an order: quote, hold the seats, raise one charge",
                   description="Answers the order and, when the space takes online payments, the checkout link. "
                               "A free order is paid at once; the buyer's own seat becomes their registration.",
                   request=OrderRequestSerializer,
                   parameters=[OpenApiParameter("Idempotency-Key", UUID, OpenApiParameter.HEADER,
                                                description="Optional UUID. A matching retry returns the original order.")],
                   responses={201: OrderPlacedSerializer, **ERRORS,
                              400: OpenApiResponse(ErrorSerializer, description="Invalid body, order rule "
                                                   "(`invalid_amount_precision`) or UUID header (`invalid_idempotency_key`)."),
                              409: OpenApiResponse(ErrorSerializer, description="Order conflict, including `idempotency_conflict`.")})
    def post(self, request, makerspace_id, event_id):
        from .orders_checkout import place_order
        event = self.event(makerspace_id, event_id)
        values = _request(request.data)
        key = request.headers.get("Idempotency-Key")
        try:
            operation_id = UUID(key) if key is not None else None
        except ValueError:
            raise ValidationError({"detail": gettext("Enter a valid UUID.")}, code="invalid_idempotency_key") from None
        order, _ = place_order(event, member=request.user, actor=request.user, request=values,
                               digest=values.pop("digest", None) or None, operation_id=operation_id)
        order.refresh_from_db()
        data = project_order(order, request=request)
        return Response({"order": data, "checkout_url": data["checkout_url"]}, status=201)


class MemberOrderDetailView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="One of my orders, with its seats and who claimed them",
                   request=None, responses={200: OrderSerializer, **ERRORS})
    def get(self, request, makerspace_id, order_id):
        order = self.order(request, makerspace_id, order_id)
        return Response(project_order(order, request=request))


class MemberOrderAttendeesView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Name or rename the people for unclaimed seats",
                   request=AttendeeAssignmentSerializer, responses={200: OrderSerializer, **ERRORS})
    def post(self, request, makerspace_id, order_id):
        from .orders_attendees import assign_attendees
        order = self.order(request, makerspace_id, order_id)
        body = AttendeeAssignmentSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        order = assign_attendees(order, member=request.user, assignments=body.validated_data["assignments"])
        return Response(project_order(order, request=request))


class MemberOrderChaseView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Re-send the claim link to attendees who have not claimed",
                   request=EmptyActionSerializer, responses={200: OrderChaseSerializer, **ERRORS})
    def post(self, request, makerspace_id, order_id):
        from .orders_attendees import chase
        order = self.order(request, makerspace_id, order_id)
        sent = chase(order, member=request.user)
        order.refresh_from_db()
        return Response({**project_order(order, request=request), "reminders_sent": sent})


class MemberOrderCancelView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Abandon an unpaid order: release its seats, void its charge",
                   request=EmptyActionSerializer, responses={200: OrderSerializer, **ERRORS})
    def post(self, request, makerspace_id, order_id):
        from .orders_cancel import cancel_pending_order
        order = self.order(request, makerspace_id, order_id)
        order = cancel_pending_order(order, actor=request.user)
        return Response(project_order(order, request=request))


class SeatRequirementsSerializer(serializers.Serializer):
    custom_form = serializers.JSONField(allow_null=True, help_text="The event's questions.")
    host_waiver = serializers.DictField(allow_null=True, help_text="{id, version, body} still to accept.")


class MemberOrderSeatClaimView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="What taking my own seat asks of me", request=None,
                   responses={200: SeatRequirementsSerializer, **ERRORS})
    def get(self, request, makerspace_id, order_id, seat_id):
        from .transfer_recipient import claim_requirements
        order = self.order(request, makerspace_id, order_id, seat_id=seat_id)
        seat = order.seats.select_related("event__makerspace").get(pk=seat_id)
        return Response(claim_requirements(seat.event, request.user))

    @extend_schema(tags=["Member events"], summary="Take my own seat in a paid order (forms and waivers apply)",
                   request=TicketClaimInputSerializer, responses={201: ClaimResultSerializer, **ERRORS})
    def post(self, request, makerspace_id, order_id, seat_id):
        from .orders_claims import claim_own_seat
        order = self.order(request, makerspace_id, order_id, seat_id=seat_id)
        body = TicketClaimInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        registration = claim_own_seat(order, seat_id, member=request.user, values=dict(body.validated_data))
        return Response({"registration_id": registration.pk, "event_id": registration.event_id,
                         "status": registration.status}, status=201)
