from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from apps.events.answer_change_session import require_answer_session
from apps.events.event_permissions import EDIT_DETAILS, MANAGE_REGISTRATIONS
from apps.events.feedback_templates import apply_feedback_template
from apps.events.serializers_admin import EventAdminSerializer, EventRegistrationAdminSerializer, EmptyActionSerializer
from apps.events.serializers_feedback import FeedbackSurveySerializer
from apps.events.serializers_staff_tools import (
    EventDuplicateSerializer, FeedbackTemplateSerializer, RegistrationAnswersSerializer,
)
from apps.events.services_clone import duplicate_event
from apps.events.services_registration_tools import edit_registration_answers, restore_registration
from apps.events.views_admin_events import _manageable_event, _manageable_registration
from apps.events.views_admin_registrations import _RegistrationActionView
from apps.events.registration_answers_read import RegistrationAnswersReadSerializer, editable_answers
from apps.events.registration_view_errors import REGISTRATION_ACTION_ERRORS
from apps.events.throttles import StaffAnswerChangeThrottle
from apps.accounts import rbac
from apps.accounts.pii_presentation import require_pii_access
from apps.admin_api.permissions import IsActiveStaff
from rest_framework.views import APIView
from apps.hardware_requests.exceptions import ErrorSerializer

ERRORS = {code: ErrorSerializer for code in (400, 401, 403, 404, 409, 503)}


class EventDuplicateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin events"], summary="Duplicate event into a standalone draft",
                   request=EventDuplicateSerializer, responses={201: EventAdminSerializer, **ERRORS})
    def post(self, request, pk):
        event = _manageable_event(request.user, pk, EDIT_DETAILS)
        serializer = EventDuplicateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        clone = duplicate_event(event, actor=request.user, **serializer.validated_data)
        return Response(EventAdminSerializer(clone, context={"request": request}).data, status=201)


class EventRegistrationAnswersView(APIView):
    permission_classes = [IsActiveStaff]
    throttle_classes = [*APIView.throttle_classes, StaffAnswerChangeThrottle]

    @extend_schema(tags=["Admin events"], summary="Read a registration's answers to correct them",
                   description="A sensitive answer and an age are named in `stored`, never returned.",
                   responses={200: RegistrationAnswersReadSerializer, **ERRORS})
    def get(self, request, pk):
        registration = _manageable_registration(request.user, pk, MANAGE_REGISTRATIONS)
        # A masked form cannot be corrected (decision 2312's rule for badges and rosters).
        require_pii_access(request.user, registration.event.makerspace_id)
        return Response(RegistrationAnswersReadSerializer(editable_answers(registration, for_staff=True)).data)

    @extend_schema(tags=["Admin events"], summary="Edit validated custom registration answers",
                   description="For a version 2 form only the answers sent change; an answer sent as null is cleared. "
                               "An answer the current form no longer takes stays stored. "
                               "A birth date staff do not see is refused with `owner_consent_required`, right or wrong. "
                               "A change that touches a private answer needs a browser session: 403 `full_session_required`.",
                   request=RegistrationAnswersSerializer,
                   responses={200: EventRegistrationAdminSerializer, **REGISTRATION_ACTION_ERRORS})
    def patch(self, request, pk):
        registration = _manageable_registration(request.user, pk, MANAGE_REGISTRATIONS)
        require_pii_access(request.user, registration.event.makerspace_id)
        serializer = RegistrationAnswersSerializer(data=request.data, context={"event": registration.event})
        serializer.is_valid(raise_exception=True)
        require_answer_session(request, registration, serializer.validated_data)
        edited = edit_registration_answers(registration, actor=request.user, **serializer.validated_data)
        # No payment summary; a private answer is named in the reply, never quoted (decision 2329).
        return Response(EventRegistrationAdminSerializer(edited, context={"reads_private_answers": rbac.can(
            request.user, rbac.Action.VIEW_FINANCE, edited.event.makerspace_id)}).data)


class EventRegistrationRestoreView(_RegistrationActionView):
    operation = staticmethod(restore_registration)

    @extend_schema(tags=["Admin events"], summary="Exactly restore a cancellation within five minutes",
                   request=EmptyActionSerializer,
                   responses={200: EventRegistrationAdminSerializer, **REGISTRATION_ACTION_ERRORS})
    def post(self, request, pk):
        return self.execute(request, pk)


class EventFeedbackTemplateView(APIView):
    permission_classes = [IsActiveStaff]

    @extend_schema(tags=["Admin events"], summary="Apply a feedback template before any response",
                   request=FeedbackTemplateSerializer,
                   responses={200: FeedbackSurveySerializer, **ERRORS})
    def post(self, request, pk):
        event = _manageable_event(request.user, pk, EDIT_DETAILS)
        serializer = FeedbackTemplateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        survey = apply_feedback_template(event, actor=request.user, **serializer.validated_data)
        survey.response_count = 0
        return Response(FeedbackSurveySerializer(survey).data)
