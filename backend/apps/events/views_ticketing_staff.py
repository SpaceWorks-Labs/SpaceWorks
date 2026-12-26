"""Staff ticketing v2 (release 2 L6): add-ons, sales rules, orders and desk collection.

Organisers holding `manage_registrations` on the event run its add-ons, sales rules and
order list. Money policy -- the per-event refund override and venue fees -- stays with the
space's event staff (`manage_events` in the makerspace), never an outside organiser.
"""

from contextlib import contextmanager, nullcontext

from django.db.models import Prefetch, Q, prefetch_related_objects
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.integrations.mail_throttles import MailResendThrottle
from apps.admin_api.permissions import IsActiveStaff

from . import event_authority, unit_scope
from .event_permissions import MANAGE_REGISTRATIONS
from .feature_gates import require_feature
from .models import Event, EventAddon, EventAddonVariant, EventOrder, EventOrderSeat, EventSalesSettings
from .serializers_order_money import StaffOrderDetailSerializer
from .serializers_ticketing_staff import (
    AddonListSerializer, AddonSerializer, DeskChargeSerializer, DeskCollectResultSerializer, DeskCollectSerializer,
    SalesSettingsSerializer, StaffOrderListSerializer, StaffOrderSerializer,
)
from .views_admin_event_detail import _manageable_event, _manageable_registration
from .views_invites import ERRORS, PAGE_PARAMETERS, paginated


class EventAddonListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="List event add-ons", tags=["Admin events"], request=None, parameters=PAGE_PARAMETERS,
                   responses={200: AddonListSerializer, **ERRORS})
    def get(self, request, pk):
        event = _manageable_event(request.user, pk, MANAGE_REGISTRATIONS)
        require_feature(event, "events.addons")
        from .addons import with_sales
        variants = with_sales(EventAddonVariant.objects.all(), variant=True)
        rows = with_sales(event.addons.all()).select_related("makerspace").prefetch_related(
            Prefetch("variants", queryset=variants),
        )
        return paginated(request, rows.order_by("pk"), AddonSerializer)

    @extend_schema(summary="Create an event add-on", tags=["Admin events"], request=AddonSerializer, responses={201: AddonSerializer, **ERRORS})
    def post(self, request, pk):
        from .addons import create_addon
        event = _manageable_event(request.user, pk, MANAGE_REGISTRATIONS)
        body = AddonSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        values = dict(body.validated_data)
        addon = create_addon(event, actor=request.user, variants=values.pop("variants", []), **values)
        return Response(AddonSerializer(addon).data, status=201)


class EventAddonDetailView(APIView):
    permission_classes = [IsActiveStaff]

    def addon(self, request, pk):
        addon = get_object_or_404(EventAddon.objects.select_related("event__makerspace"), pk=pk)
        _manageable_event(request.user, addon.event_id, MANAGE_REGISTRATIONS)
        return addon

    @extend_schema(summary="Update an event add-on", tags=["Admin events"], request=AddonSerializer, responses={200: AddonSerializer, **ERRORS})
    def patch(self, request, pk):
        from .addons import update_addon
        addon = self.addon(request, pk)
        body = AddonSerializer(addon, data=request.data, partial=True)
        body.is_valid(raise_exception=True)
        values = dict(body.validated_data)
        addon = update_addon(addon, actor=request.user, variants=values.pop("variants", None), **values)
        return Response(AddonSerializer(addon).data)

    @extend_schema(summary="Delete an event add-on", tags=["Admin events"], request=None, responses={204: None, **ERRORS})
    def delete(self, request, pk):
        from .addons import delete_addon
        delete_addon(self.addon(request, pk), actor=request.user)
        return Response(status=204)


class EventSalesSettingsView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Get event sales settings", tags=["Admin events"], request=None, responses={200: SalesSettingsSerializer, **ERRORS})
    def get(self, request, pk):
        from .orders_quote import sales_settings
        event = _manageable_event(request.user, pk, MANAGE_REGISTRATIONS)
        require_feature(event, "events.orders")
        return Response(SalesSettingsSerializer(sales_settings(event)).data)

    @extend_schema(summary="Update event sales settings", tags=["Admin events"], request=SalesSettingsSerializer,
                   responses={200: SalesSettingsSerializer, **ERRORS})
    def put(self, request, pk):
        from django.db import transaction
        from apps.audit.services import record
        event = _manageable_event(request.user, pk, MANAGE_REGISTRATIONS)
        require_feature(event, "events.orders")
        body = SalesSettingsSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        with transaction.atomic():
            from apps.core.lock_order import lock_makerspaces
            lock_makerspaces((event.makerspace_id,), role="write")
            row, _ = EventSalesSettings.objects.select_for_update().get_or_create(
                event=event, defaults={"makerspace": event.makerspace})
            before = SalesSettingsSerializer(row).data
            for key, value in body.validated_data.items():
                setattr(row, key, value)
            row.updated_by = request.user
            row.save()
            after = SalesSettingsSerializer(row).data
            record(request.user, "event.sales_settings_updated", makerspace=event.makerspace, target=event,
                   meta={"fields": sorted(body.validated_data), "before": {key: before[key] for key in body.validated_data},
                         "after": {key: after[key] for key in body.validated_data}})
        return Response(after)


class EventOrderListView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="List event orders", tags=["Admin events"], request=None, parameters=PAGE_PARAMETERS,
                   description="Orders with their seats: unclaimed seats stay visible to the organiser, "
                               "and a disputed payment is flagged (nothing is cancelled automatically).",
                   responses={200: StaffOrderListSerializer, **ERRORS})
    def get(self, request, pk):
        event = _manageable_event(request.user, pk, MANAGE_REGISTRATIONS)
        require_feature(event, "events.orders")
        rows = (EventOrder.objects.filter(event=event) | EventOrder.objects.filter(
            series_id=event.series_id, series__isnull=False, seats__event=event,
            kind=EventOrder.Kind.PASS)).filter(makerspace_id=event.makerspace_id).distinct()
        seats = EventOrderSeat.objects.filter(makerspace_id=event.makerspace_id).select_related("line")
        visible_seats = Q(event=event)
        if _can_manage_series_orders(request.user, event.series, event.makerspace_id):
            visible_seats |= Q(order__kind=EventOrder.Kind.PASS, event__series_id=event.series_id,
                               event__makerspace_id=event.makerspace_id)
        seats = seats.filter(visible_seats)
        rows = unit_scope.narrow(rows, request.user, event.makerspace_id, "buyer_id")
        seats = unit_scope.narrow(seats, request.user, event.makerspace_id, "registration__member_id")
        rows = rows.select_related("buyer", "event", "series").prefetch_related("lines", Prefetch("seats", queryset=seats))
        with places_read(request.user, event.series, event.makerspace_id):
            return paginated(request, rows.order_by("-created_at", "-pk"), StaffOrderSerializer,
                             context={"request": request})


def _can_manage_series_orders(actor, series, makerspace_id):
    return bool(series and series.makerspace_id == makerspace_id
                and event_authority.can(actor, series, MANAGE_REGISTRATIONS))


def places_read(actor, series, makerspace_id):
    """Series staff read under the series; everybody else keeps the admission their event already gave them."""
    if _can_manage_series_orders(actor, series, makerspace_id):
        return series_places_read(actor, series)
    return nullcontext()


@contextmanager
def series_places_read(actor, series):
    """A pass has a place at every occurrence, so series staff read them under the series, not under one event.
    This is an admission of its own (`runtime_registry`): the caller's ends where it starts."""
    from .services_preflight import fresh_actor
    from .services_write_boundary import read_boundary

    def standing(fresh):
        event_authority.require(fresh_actor(actor), fresh, MANAGE_REGISTRATIONS)
    with read_boundary(series, actor=actor, command="views_ticketing_staff.series_places_read", revalidate=standing):
        yield


class _StaffOrderView(APIView):
    permission_classes = [IsActiveStaff]

    def answer(self, request, pk):
        order = self.order(request, pk)
        with places_read(request.user, order.series, order.makerspace_id):
            return Response(StaffOrderDetailSerializer(order, context={"request": request}).data)

    def order(self, request, pk):
        """The order with the places this caller may see; refuses like a missing one otherwise."""
        orders = EventOrder.objects.select_related("buyer", "event", "series")
        order = get_object_or_404(orders, pk=pk)
        seats = order.seats.filter(makerspace_id=order.makerspace_id, event__makerspace_id=order.makerspace_id)
        series_allowed = _can_manage_series_orders(request.user, order.series, order.makerspace_id)
        event_id = order.event_id
        if event_id is None:
            seats = seats.filter(event__series_id=order.series_id)
            occurrence_ids = seats.values("event_id")
            occurrences = Event.objects.filter(pk__in=occurrence_ids)
            allowed = event_authority.events_for(request.user, MANAGE_REGISTRATIONS, occurrences)
            event_id = allowed.order_by("pk").values_list("pk", flat=True).first()
            if event_id is None:
                if not series_allowed:
                    # Preserve the ordinary 403/404 refusal for actors without order authority.
                    first_seat_event = seats.order_by("pk").values_list("event_id", flat=True).first()
                    _manageable_event(request.user, first_seat_event, MANAGE_REGISTRATIONS)
                raise NotFound()
        event = _manageable_event(request.user, event_id, MANAGE_REGISTRATIONS)
        if event.makerspace_id != order.makerspace_id:
            raise NotFound()
        require_feature(event, "events.orders")
        unit_scope.require(request.user, order.makerspace_id, order.buyer_id)
        seats = unit_scope.narrow(seats, request.user, order.makerspace_id, "registration__member_id")
        if not series_allowed:
            seats = seats.filter(event=event)
        prefetch_related_objects([order], "lines", Prefetch("seats", queryset=seats.select_related("line", "event")))
        return order


class EventOrderDetailView(_StaffOrderView):
    @extend_schema(summary="Get an event order", tags=["Admin events"], request=None, responses={200: StaffOrderDetailSerializer, **ERRORS})
    def get(self, request, pk):
        return self.answer(request, pk)


class EventOrderSeatGiveBackView(_StaffOrderView):
    @extend_schema(summary="Give one unclaimed paid place back", tags=["Admin events"], request=None,
                   description="Ends one paid place nobody has taken and opens a refund case for its share. No money "
                               "moves until staff decide the case; the order's other places stay. Refuses with "
                               "`place_not_empty` (409) once the place was taken or given back.",
                   responses={200: StaffOrderDetailSerializer, **ERRORS})
    def post(self, request, pk, seat_id):
        from .orders_money_back import give_back_place
        seat = next((row for row in self.order(request, pk).seats.all() if row.pk == seat_id), None)
        if seat is None:
            raise NotFound()
        give_back_place(seat.event, actor=request.user, seat_id=seat.pk)
        return self.answer(request, pk)


class EventRegistrationCollectPaymentView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin events"], summary="What the desk is about to collect for this ticket",
                   responses={200: DeskChargeSerializer, **ERRORS})
    def get(self, request, pk):
        from .services_checkin import desk_charge
        registration = _manageable_registration(request.user, pk, "check_in")
        return Response(DeskChargeSerializer(desk_charge(registration, actor=request.user)).data)

    @extend_schema(tags=["Admin events"], summary="Collect a pending ticket payment at the check-in desk",
                   request=DeskCollectSerializer, responses={200: DeskCollectResultSerializer, **ERRORS})
    def post(self, request, pk):
        from .services_checkin import collect_at_desk
        registration = _manageable_registration(request.user, pk, "check_in")
        body = DeskCollectSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        result = collect_at_desk(registration, actor=request.user, **body.validated_data)
        payment = result["payment"]
        return Response({"payment_id": payment.pk, "payment_status": payment.status,
                         "checkout_url": result["checkout_url"]})




class PayLinkInputSerializer(serializers.Serializer):
    send = serializers.BooleanField(default=False, help_text="Also email the link to the guest's account address.")


class PayLinkResultSerializer(serializers.Serializer):
    pay_link = serializers.CharField()
    sent = serializers.BooleanField(help_text="Whether the mail was really handed over for sending.")
    reason = serializers.CharField(allow_blank=True, help_text="Why not: email_off, address_blocked, limit_reached, "
                                   "opted_out, no_address, already_sent or failed. Blank when sent or not asked.")
    sent_at = serializers.DateTimeField(required=False, help_text="With already_sent: when it went.")


class EventRegistrationPayLinkView(APIView):
    permission_classes = [IsActiveStaff]

    def get_throttles(self):
        return [*super().get_throttles(), MailResendThrottle()]

    @extend_schema(tags=["Admin events"], summary="The link a guest pays their ticket through (Add guest)",
                   request=PayLinkInputSerializer, responses={200: PayLinkResultSerializer, **ERRORS})
    def post(self, request, pk):
        from .orders_pay_link import pay_link
        registration = _manageable_registration(request.user, pk, MANAGE_REGISTRATIONS)
        body = PayLinkInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        url, delivery = pay_link(registration, actor=request.user, send=body.validated_data["send"])
        return Response(PayLinkResultSerializer({"pay_link": url, **delivery}).data)
