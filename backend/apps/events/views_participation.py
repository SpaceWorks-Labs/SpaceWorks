"""Lane L21a routes: per-event switches, attendance confirmation and re-accepting a declined registration."""
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.admin_api.permissions import IsActiveStaff
from apps.audit import services as audit

from . import attendance_confirmation, event_authority, unit_scope
from .hackathons.api_base import ProgrammeCommandThrottle, ProgrammeView
from .hackathons.api_schema import ERRORS
from .models import Event, EventRegistration
from .models_participation import EventAttendanceReply, EventAttendanceRound, EventParticipationSettings
from .serializers_participation import (
    AttendanceReplyInput, AttendanceRoundSerializer, AttendanceSendInput, AttendanceSummarySerializer,
    OwnAttendanceSerializer, ParticipationSettingsSerializer, ReacceptResultSerializer,
)

SWITCHES = ("stage_advanced_email", "attendance_free_on_no", "crew_signup_open", "crew_approval_required",
            "crew_public_section")
TAGS = ["Event participation"]


def project_settings(row):
    return {key: getattr(row, key) for key in SWITCHES}


class ParticipationSettingsView(ProgrammeView):
    permission_classes = [IsActiveStaff]

    @extend_schema(summary="Get participation settings", tags=TAGS, request=None, responses={200: ParticipationSettingsSerializer, **ERRORS})
    def get(self, request, pk):
        event = event_authority.get_event(request.user, pk, "manage_registrations")
        return Response(project_settings(EventParticipationSettings.for_event(event)))

    @extend_schema(tags=TAGS, request=ParticipationSettingsSerializer,
                   responses={200: ParticipationSettingsSerializer, **ERRORS},
                   summary="Per-event switches: stage email, free the place on No, crew sign-up and section")
    def patch(self, request, pk):
        from .services_write_boundary import write_boundary
        event = event_authority.get_event(request.user, pk, None)
        data = ParticipationSettingsSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        from .services_preflight import fresh_actor
        with write_boundary(event, lock_only_tenants=(),
            pii_tenants=(event.makerspace_id,), write_tenants=(event.makerspace_id,),
            actor=request.user, command="views_participation.patch",
            revalidate=lambda fresh: event_authority.require(fresh_actor(request.user), fresh, None)):
            event_authority.require(request.user, Event.objects.get(pk=pk), None)
            row, _ = EventParticipationSettings.objects.select_for_update().get_or_create(
                event=event, defaults={"makerspace": event.makerspace})
            changed = sorted(key for key, value in data.validated_data.items() if getattr(row, key) != value)
            for key, value in data.validated_data.items():
                setattr(row, key, value)
            row.updated_by = request.user
            row.save()
            audit.record(request.user, "event.participation_settings_updated", makerspace=event.makerspace,
                         target=event, meta={"event_id": event.pk, "changed": changed})
        return Response(project_settings(row))


class AttendanceStaffView(ProgrammeView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ProgrammeCommandThrottle]

    def summary(self, event, actor):
        replies = EventAttendanceReply.objects.filter(event=event)
        counts = replies.aggregate(asked=Count("pk"), yes=Count("pk", filter=Q(answer="yes")),
                                   no=Count("pk", filter=Q(answer="no")), pending=Count("pk", filter=Q(answer="")),
                                   released=Count("pk", filter=Q(effect__in=("released", "due_case"))),
                                   left_to_staff=Count("pk", filter=Q(effect="left_to_staff")))
        rounds = EventAttendanceRound.objects.filter(event=event).order_by("-created_at")[:10]
        return {**counts, "next_send_at": attendance_confirmation.next_send_at(event, actor),
                "free_on_no": EventParticipationSettings.for_event(event).attendance_free_on_no,
                "rounds": AttendanceRoundSerializer(rounds, many=True).data}

    @extend_schema(summary="List attendance replies", tags=TAGS, request=None, responses={200: AttendanceSummarySerializer, **ERRORS})
    def get(self, request, pk):
        event = event_authority.get_event(request.user, pk, "manage_registrations")
        attendance_confirmation.require_feature(event)
        return Response(self.summary(event, request.user))

    @extend_schema(tags=TAGS, request=AttendanceSendInput, responses={201: AttendanceSummarySerializer, **ERRORS},
                   summary="Ask registered people whether they are still coming (staff only; nobody twice within 12 hours)")
    def post(self, request, pk):
        event = event_authority.get_event(request.user, pk, "manage_registrations")
        data = AttendanceSendInput(data=request.data)
        data.is_valid(raise_exception=True)
        attendance_confirmation.send(event, actor=request.user, kind=data.validated_data["kind"])
        return Response(self.summary(event, request.user), status=201)


class AttendanceMemberView(ProgrammeView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ProgrammeCommandThrottle]

    def own(self, request, pk):
        reply = get_object_or_404(EventAttendanceReply.objects.select_related("event__makerspace", "registration"),
                                  event_id=pk, registration__member=request.user)
        attendance_confirmation.require_feature(reply.event)
        return reply

    def project(self, reply, *, actor):
        from .services_write_boundary import read_boundary
        from .services_preflight import fresh_actor

        def standing(fresh):
            live = fresh_actor(actor)
            get_object_or_404(EventAttendanceReply, pk=reply.pk, event=fresh, registration__member=live)
        with read_boundary(reply.event, actor=actor, command="views_participation.AttendanceMemberView.project",
                           revalidate=standing, context={"owner_member_id": actor.pk}):
            return self.project_admitted(reply)

    def project_admitted(self, reply):
        event = reply.event
        return {"event_id": event.pk, "event_title": event.title, "starts_at": event.starts_at,
                "timezone_name": event.timezone_name, "registration_id": reply.registration_id, "answer": reply.answer or None, "note": reply.note,
                "replied_at": reply.replied_at, "effect": reply.effect,
                "place_held": attendance_confirmation.holds_place(reply.registration),
                "free_on_no": EventParticipationSettings.for_event(event).attendance_free_on_no}

    @extend_schema(summary="Get my attendance reply", tags=TAGS, request=None, responses={200: OwnAttendanceSerializer, **ERRORS})
    def get(self, request, pk):
        return Response(self.project(self.own(request, pk), actor=request.user))

    @extend_schema(tags=TAGS, request=AttendanceReplyInput, responses={200: OwnAttendanceSerializer, **ERRORS},
                   summary="Answer \"Are you still coming?\" with an optional note to the organisers")
    def post(self, request, pk):
        reply = self.own(request, pk)
        data = AttendanceReplyInput(data=request.data)
        data.is_valid(raise_exception=True)
        attendance_confirmation.reply(reply.registration, actor=request.user, **data.validated_data)
        return Response(self.project(self.own(request, pk), actor=request.user))


class RegistrationReacceptView(ProgrammeView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [ProgrammeCommandThrottle]

    @extend_schema(tags=TAGS, request=None, responses={200: ReacceptResultSerializer, **ERRORS},
                   summary="Re-accept a declined registration when a place is free")
    def post(self, request, pk, registration_id):
        from apps.payments.models import Payment
        from .services_registration_state import reaccept_registration
        event = event_authority.get_event(request.user, pk, "manage_registrations")
        registration = get_object_or_404(EventRegistration, pk=registration_id, event=event)
        unit_scope.require(request.user, event.makerspace_id, registration.member_id)
        row = reaccept_registration(registration, actor=request.user)
        due = Payment.objects.filter(subject_type=Payment.SubjectType.EVENT_REGISTRATION, subject_id=row.pk,
                                     status=Payment.Status.PENDING).exists()
        return Response({"id": row.pk, "status": row.status, "payment_due": due})

