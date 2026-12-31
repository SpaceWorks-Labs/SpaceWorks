from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from apps.events.contributions.api_common import ProgrammeView, paginated, page_schema
from apps.events.contributions.models_shifts import EventShift
from apps.events.contributions.projections import shift
from apps.events.contributions.serializers import ShiftSerializer, CommandSerializer, ERRORS
from apps.events.contributions.ports import ports
from .models_queue import OfficeHoursBooking
from .office_hours_workflow import book, cancel
from .projections import booking
from .serializers import BookingSerializer, BookingInputSerializer
from .views_help import collection_standing


class OfficeHoursListView(ProgrammeView):
    @extend_schema(summary="List mentor office-hour slots", responses={200: page_schema("OfficeHoursSlotPage", ShiftSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        event = self.event(request, pk, makerspace_id,
            standing=lambda event: collection_standing(event, request.user))
        own = ports().teams.own_ids(actor_id=request.user.pk, event_id=pk)
        for team_id in own:
            ports().teams.require_eligible(event_id=pk, team_id=team_id, at=timezone.now(), actor=request.user)
        if not own:
            # A drop-in attendee of an event without teams (#128 C-36, E2-f); refuses everyone else.
            from .help_workflow import _attendee
            _attendee(request.user, event)
        rows = EventShift.objects.filter(event_id=pk, kind="office_hours", state="open").select_related("event").order_by("starts_at", "pk")
        return paginated(request, rows, shift)


class OfficeHoursBookingListView(ProgrammeView):
    @extend_schema(summary="List my office-hour bookings", responses={200: page_schema("OfficeHoursBookingPage", BookingSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        self.event(request, pk, makerspace_id,
            standing=lambda event: collection_standing(event, request.user))
        own = ports().teams.own_ids(actor_id=request.user.pk, event_id=pk)
        return paginated(request, OfficeHoursBooking.objects.filter(event_id=pk).filter(
            Q(team_id__in=own) | Q(team__isnull=True, booked_by=request.user)).select_related("slot", "event").order_by("pk"), booking)


class OfficeHoursBookingCreateView(ProgrammeView):
    @extend_schema(summary="Book a mentor office-hour slot", request=BookingInputSerializer, responses={201: BookingSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, slot_id):
        self.gate(request, pk, makerspace_id)
        payload = self.input(request, BookingInputSerializer)
        def standing(event):
            if payload.get("team_id") is not None:
                ports().teams.require_member(actor_id=request.user.pk, event_id=event.pk, team_id=payload["team_id"])
            else:
                from .help_workflow import attendee_standing
                attendee_standing(request.user, event)
        self.event(request, pk, makerspace_id, standing=standing)
        result = book(actor=request.user, event_id=pk, slot_id=slot_id, payload=payload)
        return Response(booking(result.row), status=result.status)


class OfficeHoursBookingCancelView(ProgrammeView):
    @extend_schema(summary="Cancel a mentor office-hour booking", request=CommandSerializer, responses={200: BookingSerializer, **ERRORS})
    def post(self, request, pk, makerspace_id, booking_id):
        def standing(event):
            row = get_object_or_404(OfficeHoursBooking, event=event, pk=booking_id)
            if row.team_id is None:
                get_object_or_404(OfficeHoursBooking, pk=row.pk, booked_by=request.user)
            else:
                ports().teams.require_member(actor_id=request.user.pk, event_id=event.pk, team_id=row.team_id)
        self.event(request, pk, makerspace_id, standing=standing)
        result = cancel(actor=request.user, event_id=pk, booking_id=booking_id,
                        payload=self.input(request, CommandSerializer))
        return Response(booking(result.row))
