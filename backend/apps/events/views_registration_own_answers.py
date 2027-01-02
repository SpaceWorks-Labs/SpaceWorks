"""The member reads and corrects the answers of their own registration (api-contract-r2 F3)."""
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.hardware_requests.exceptions import ErrorSerializer
from apps.makerspaces.guards import require_module

from .member_history import registrations_for_space
from .participant_access import participant_space
from .registration_answers_read import RegistrationAnswersReadSerializer, owner_answers
from .serializers_staff_tools import RegistrationAnswersSerializer
from .services_registration_own import edit_own_registration_answers
from .throttles import AnswerChangeThrottle

ERRORS = {code: ErrorSerializer for code in (400, 401, 403, 404, 409, 423, 429, 503)}


class MemberEventRegistrationAnswersView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [*APIView.throttle_classes, AnswerChangeThrottle]
    throttle_scope = "event_register"  # the budget of the other changes to an event registration

    def _registration(self, request, makerspace_id, pk):
        space = participant_space(request.user, makerspace_id, pk)
        require_module(space, "events")
        registration = get_object_or_404(
            registrations_for_space(space, request.user, include_disabled_hosts=True)
            .select_related("event__makerspace"), pk=pk)
        require_module(registration.event.makerspace, "events")
        return registration

    def _answer(self, registration):
        return Response(RegistrationAnswersReadSerializer(owner_answers(registration, actor=self.request.user)).data)

    @extend_schema(tags=["Member events"], summary="Read the answers of the caller's event registration",
                   responses={200: RegistrationAnswersReadSerializer, **ERRORS})
    def get(self, request, makerspace_id, pk):
        return self._answer(self._registration(request, makerspace_id, pk))

    @extend_schema(tags=["Member events"], summary="Correct the answers of the caller's event registration",
                   description="For a version 2 form only the answers sent change; an answer sent as null is cleared. "
                               "Allowed until the event starts; on an event that needs approval only until it is approved. "
                               "After that 409 `answers_closed`: the organisers can still correct them.",
                   request=RegistrationAnswersSerializer,
                   responses={200: RegistrationAnswersReadSerializer, **ERRORS})
    def patch(self, request, makerspace_id, pk):
        registration = self._registration(request, makerspace_id, pk)
        serializer = RegistrationAnswersSerializer(data=request.data, context={"event": registration.event})
        serializer.is_valid(raise_exception=True)
        edited = edit_own_registration_answers(registration, actor=request.user, **serializer.validated_data)
        return self._answer(edited)
