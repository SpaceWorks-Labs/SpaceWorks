"""Seat claims, ticket transfers, type changes and series passes for members (release 2 L6)."""

from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils.translation import gettext
from drf_spectacular.utils import extend_schema, extend_schema_field, OpenApiParameter, OpenApiResponse
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.hardware_requests.exceptions import ErrorSerializer
from apps.hardware_requests.submission_idempotency import IDEMPOTENCY_HEADER
from apps.payments.money_fields import MoneyField
from .models import Event, EventPassType, EventRegistration, EventSeries
from .serializers_ticketing_orders import (
    ClaimPreviewSerializer, ClaimResultSerializer, OrderPlacedSerializer, OrderSerializer, TicketClaimInputSerializer,
    TransferInputSerializer, TransferResultSerializer,
)
from .transfer_recipient import claim_requirements, requirements
from .views_ticketing_orders import ERRORS, MemberOrderView, project_order

KEY = OpenApiParameter("Idempotency-Key", UUID, OpenApiParameter.HEADER,
                       description="Optional UUID. Repeat the same request with the same key to recover its result.")
KEY_ERRORS = {**ERRORS, 400: OpenApiResponse(ErrorSerializer, description="Invalid body or `invalid_idempotency_key`.")}


def _operation_id(request):
    key = request.headers.get("Idempotency-Key")
    try:
        return UUID(key) if key is not None else None
    except ValueError:
        raise ValidationError({"detail": gettext("Enter a valid UUID.")}, code="invalid_idempotency_key") from None


def _first_name(user):
    return (user.first_name or user.display_name or "Someone").split(" ")[0]


class TicketClaimView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Preview a seat someone bought for me", request=None,
                   responses={200: ClaimPreviewSerializer, **ERRORS})
    def get(self, request, token):
        from .orders_claims import open_claim
        from .services_write_boundary import read_boundary
        seat = open_claim(token, request.user)
        def revalidate(fresh):
            nonlocal seat
            seat = open_claim(token, request.user)
            get_object_or_404(Event, pk=fresh.pk, order_seats__pk=seat.pk, makerspace_id=fresh.makerspace_id)
            self.space(fresh.makerspace_id)
        with read_boundary(seat.event, actor=request.user,
                           command="views_ticketing_claims.TicketClaimView.get", revalidate=revalidate):
            email = (request.user.email or "").strip().lower()
            matches = bool(seat.registration_id or email and email == seat.attendee_email.strip().lower())
            return Response({"event_id": seat.event_id, "makerspace_id": seat.event.makerspace_id,
                             "makerspace_slug": seat.event.makerspace.slug,
                             "event_title": seat.event.title, "starts_at": seat.event.starts_at,
                             "timezone_name": seat.event.timezone_name,
                             "ticket_type": seat.line.ticket_type.name if seat.line.ticket_type_id else seat.line.label,
                             "from_name": _first_name(seat.order.buyer),
                             "email_matches": matches, "registration_id": seat.registration_id,
                             **(claim_requirements(seat.event, request.user) if matches and not seat.registration_id
                                else {"custom_form": None, "host_waiver": None})})

    @extend_schema(tags=["Member events"], summary="Claim the seat: it becomes my registration",
                   request=TicketClaimInputSerializer, responses={201: ClaimResultSerializer, **ERRORS})
    def post(self, request, token):
        from .orders_claims import claim
        body = TicketClaimInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        registration = claim(token, user=request.user, values=dict(body.validated_data))
        return Response({"registration_id": registration.pk, "event_id": registration.event_id,
                         "status": registration.status}, status=201)


class TicketTransferOfferView(MemberOrderView):
    def registration(self, request, makerspace_id, pk):
        from apps.makerspaces.models import Makerspace
        from apps.makerspaces.servability import servable_queryset
        registration = get_object_or_404(EventRegistration, pk=pk, member=request.user,
            event__makerspace_id=makerspace_id, event__makerspace__in=servable_queryset(Makerspace.objects.all()))
        self.space(makerspace_id)
        return registration

    @extend_schema(tags=["Member events"], summary="Offer my ticket to someone else (they accept by email link)",
                   description="Send an `Idempotency-Key` to make retries safe: a replay answers 200 with the "
                               "first transfer and sends no second email; the same key for another address is 409.",
                   request=TransferInputSerializer, parameters=[IDEMPOTENCY_HEADER],
                   responses={201: TransferResultSerializer, 200: TransferResultSerializer, **KEY_ERRORS,
                              409: OpenApiResponse(ErrorSerializer, description="`idempotency_key_reused`.")})
    def post(self, request, makerspace_id, pk):
        from .transfers import offer_transfer_once
        from apps.hardware_requests.submission_idempotency import SubmissionKey
        registration = self.registration(request, makerspace_id, pk)
        body = TransferInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        key = SubmissionKey.parse(request.headers.get("Idempotency-Key", "").strip(), actor=request.user,
                                  operation="ticket_transfer_offer", payload={
                                      "registration": registration.pk,
                                      "email": body.validated_data["email"].strip().lower()})
        transfer, replayed = offer_transfer_once(registration, actor=request.user,
                                                 to_email=body.validated_data["email"], key=key)
        return Response({"id": transfer.pk, "status": transfer.status, "expires_at": transfer.expires_at},
                        status=200 if replayed else 201)

    @extend_schema(tags=["Member events"], summary="Take back my ticket offer (the emailed link stops working)",
                   description="Safe to repeat: with no offer waiting it answers 204 too.",
                   request=None, responses={204: None, **ERRORS})
    def delete(self, request, makerspace_id, pk):
        from .transfers import cancel_transfer
        cancel_transfer(self.registration(request, makerspace_id, pk), actor=request.user)
        return Response(status=204)


class TicketTransferAcceptView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Preview a ticket offered to me", request=None,
                   responses={200: ClaimPreviewSerializer, **ERRORS})
    def get(self, request, token):
        from .transfers import open_offer, require_no_approval
        from .services_write_boundary import read_boundary
        transfer = open_offer(token, request.user)
        def revalidate(fresh):
            nonlocal transfer
            transfer = open_offer(token, request.user)
            get_object_or_404(Event, pk=fresh.pk, registrations__transfers__pk=transfer.pk,
                              makerspace_id=fresh.makerspace_id)
            self.space(fresh.makerspace_id)
        with read_boundary(transfer.registration.event, actor=request.user,
                           command="views_ticketing_claims.TicketTransferAcceptView.get", revalidate=revalidate) as event:
            registration = transfer.registration
            taken = transfer.status == "accepted"
            if not taken:
                require_no_approval(event)  # before the person fills in anything (decision 2361)
            matches = taken or (request.user.email or "").strip().lower() == transfer.to_email
            return Response({"event_id": event.pk, "makerspace_id": event.makerspace_id,
                             "makerspace_slug": event.makerspace.slug, "event_title": event.title,
                             "starts_at": event.starts_at, "timezone_name": event.timezone_name,
                             "ticket_type": registration.ticket_type.name if registration.ticket_type_id else "",
                             "from_name": _first_name(transfer.from_member), "email_matches": matches,
                             "registration_id": registration.pk if taken else None,
                             **(requirements(event, request.user) if matches and not taken
                                else {"custom_form": None, "host_waiver": None})})

    @extend_schema(tags=["Member events"], summary="Accept the ticket: the registration becomes mine",
                   description="The new holder sends their own answers and accepts the current host waiver "
                               "(`host_waiver_required` without it). Nothing of the former holder's carries over.",
                   request=TicketClaimInputSerializer, responses={201: ClaimResultSerializer, **ERRORS})
    def post(self, request, token):
        from .transfers import accept
        body = TicketClaimInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        registration = accept(token, user=request.user, values=dict(body.validated_data))
        return Response({"registration_id": registration.pk, "event_id": registration.event_id,
                         "status": registration.status}, status=201)


class TypeChangeInputSerializer(serializers.Serializer):
    ticket_type_id = serializers.IntegerField(min_value=1, required=False)
    digest = serializers.CharField(max_length=64, required=False, allow_blank=True)
    preview = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if not attrs["preview"] and "ticket_type_id" not in attrs:
            raise ValidationError({"ticket_type_id": gettext("Choose a ticket type.")}, code="required")
        return attrs


class TypeChangeResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=("changed", "payment_required", "available", "quoted", "payment_pending"))
    registration_id = serializers.IntegerField()
    order = OrderSerializer(allow_null=True)
    checkout_url = serializers.CharField(allow_blank=True)
    currency = serializers.CharField(required=False)
    difference = MoneyField(max_digits=13, decimal_places=3, required=False)
    digest = serializers.CharField(required=False)


class TicketTypeChangeView(MemberOrderView):
    @extend_schema(tags=["Member events"], summary="Change my ticket type (pay the difference, or get it back)",
                   description="Use preview to read a pending change or quote a target without changing the ticket.",
                   parameters=[KEY],
                   request=TypeChangeInputSerializer, responses={200: TypeChangeResultSerializer, **KEY_ERRORS,
                       409: OpenApiResponse(ErrorSerializer, description="`type_change_pending`, `payment_settlement_pending`, "
                           "`type_change_not_allowed`, `transfer_not_allowed`, `idempotency_conflict`, `price_changed` or `sold_out`.")})
    def post(self, request, makerspace_id, pk):
        from .orders_type_change import change_type
        from apps.makerspaces.models import Makerspace
        from apps.makerspaces.servability import servable_queryset
        registration = get_object_or_404(EventRegistration, pk=pk, member=request.user,
            event__makerspace_id=makerspace_id, event__makerspace__in=servable_queryset(Makerspace.objects.all()))
        self.space(makerspace_id)
        body = TypeChangeInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        values = body.validated_data
        if values["preview"]:
            return self.preview(request, registration, values.get("ticket_type_id"))
        result = change_type(registration, actor=request.user, ticket_type_id=values["ticket_type_id"],
                             digest=values.get("digest") or None, operation_id=_operation_id(request))
        order = project_order(result["order"], request=request) if result["order"] else None
        return Response({"status": result["status"], "registration_id": registration.pk, "order": order,
                         "checkout_url": order["checkout_url"] if order else ""})

    def preview(self, request, registration, ticket_type_id):
        from apps.presence.guard import require_active_principal
        from .orders_pricing import paid_ticket_price
        from .orders_type_change import change_quote, pending_change
        from .services_write_boundary import read_boundary
        from .transfers import require_transfers

        def standing(event):
            require_active_principal(request.user, event.makerspace)
            get_object_or_404(EventRegistration.objects.only("pk"), pk=registration.pk, event=event,
                              member=request.user)

        result = {"status": "available", "registration_id": registration.pk, "order": None, "checkout_url": ""}
        with read_boundary(registration.event, actor=request.user, command="orders_type_change.change_type",
                           revalidate=standing, context={"registration": registration, "owner_member_id": request.user.pk,
                               "read_subject": ("registration", registration.pk, request.user.pk)}) as event:
            registration = get_object_or_404(EventRegistration, pk=registration.pk, event=event, member=request.user)
            registration.event = event
            pending = pending_change(registration)
            if not pending:
                require_transfers(registration, flag="type_changes_allowed")
                if ticket_type_id:
                    quote, difference, _, _ = change_quote(registration, request.user, ticket_type_id)
                    result.update(status="quoted", currency=quote.currency, difference=str(difference), digest=quote.digest)
                else:
                    _, payment = paid_ticket_price(registration)
                    if payment is not None and payment.status == "pending":
                        result.update(status="payment_pending")
        if pending and pending.buyer_id == request.user.pk:
            order = project_order(pending, request=request)
            result.update(status="payment_required", order=order, checkout_url=order["checkout_url"])
        elif pending:
            result.update(status="payment_pending")
        return Response(result)


class CoveredDateSerializer(serializers.Serializer):
    starts_at = serializers.DateTimeField()
    timezone_name = serializers.CharField()


class PassTypeSerializer(serializers.ModelSerializer):
    currency = serializers.SerializerMethodField()
    # Persona F1: the dates one pass covers today (public, published, ahead), the same for every pass of the series.
    covered_dates = serializers.SerializerMethodField()

    class Meta:
        model = EventPassType
        fields = ("id", "name", "amount", "currency", "capacity", "occurrence_refund_amount", "sales_end_at",
                  "is_active", "covered_dates")

    def get_currency(self, obj) -> str:
        from .serializers_ticketing_staff import space_currency
        return space_currency(obj)

    @extend_schema_field(CoveredDateSerializer(many=True))
    def get_covered_dates(self, obj):
        return self.context.get("covered_dates", [])


class PassBuySerializer(serializers.Serializer):
    pass_type_id = serializers.IntegerField(min_value=1)
    digest = serializers.CharField(max_length=64, required=False, allow_blank=True)


class MemberSeriesPassView(MemberOrderView):
    def series(self, makerspace_id, series_id):
        return get_object_or_404(EventSeries.objects.select_related("makerspace"), pk=series_id,
                                 makerspace=self.space(makerspace_id), is_public=True)

    @extend_schema(tags=["Member events"], summary="Passes on sale for a series", request=None,
                   responses={200: PassTypeSerializer(many=True), **ERRORS})
    def get(self, request, makerspace_id, series_id):
        from .passes import _require_feature, covered_occurrences
        series = self.series(makerspace_id, series_id)
        _require_feature(series)
        covered = [{"starts_at": event.starts_at, "timezone_name": event.timezone_name}
                   for event in covered_occurrences(series)]
        context = {"covered_dates": CoveredDateSerializer(covered, many=True).data}
        return Response(PassTypeSerializer(series.pass_types.filter(is_active=True), many=True, context=context).data)

    @extend_schema(tags=["Member events"], summary="Buy a pass covering every upcoming occurrence",
                   request=PassBuySerializer, parameters=[KEY], responses={201: OrderPlacedSerializer, **KEY_ERRORS,
                       409: OpenApiResponse(ErrorSerializer, description="`sold_out`, `price_changed`, `already_registered`, "
                           "`pass_order_pending` or `idempotency_conflict`.")})
    def post(self, request, makerspace_id, series_id):
        from .passes import place_pass_order
        series = self.series(makerspace_id, series_id)
        body = PassBuySerializer(data=request.data)
        body.is_valid(raise_exception=True)
        order, _payment = place_pass_order(series, member=request.user, actor=request.user,
                                           pass_type_id=body.validated_data["pass_type_id"],
                                           digest=body.validated_data.get("digest") or None,
                                           operation_id=_operation_id(request))
        order.refresh_from_db()
        data = project_order(order, request=request)
        return Response({"order": data, "checkout_url": data["checkout_url"]}, status=201)
