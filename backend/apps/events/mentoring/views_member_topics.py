"""Members discover help categories through their live event participation."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from apps.events.contributions.api_common import ProgrammeView, paginated, page_schema
from apps.events.contributions.serializers import ERRORS
from apps.events.models import EventRegistration
from apps.events.registration_access import require_registration_access
from apps.events.submissions.boundary_runtime import ProgrammeBoundary
from .models_queue import EventHelpType
from .policy import drop_in_allowed


def _participant(event, actor):
    # Drop-in attendees have no application or contributor role. Keep this
    # read-only standing local to mentoring, before its switches are disclosed.
    if drop_in_allowed(event) and EventRegistration.objects.filter(
            event=event, member=actor, status__in=("registered", "attended")).exists():
        return
    else:
        ProgrammeBoundary().participant_standing(event, actor)


class MemberHelpTopicSerializer(serializers.Serializer):
    key = serializers.CharField()
    label = serializers.CharField()


class MemberHelpTopicListView(ProgrammeView):
    @extend_schema(summary="List help categories for participants", tags=["Event mentoring"], responses={200: page_schema("MemberHelpTopicPage", MemberHelpTopicSerializer), **ERRORS})
    def get(self, request, pk, makerspace_id):
        event = self.event(request, pk, makerspace_id,
            standing=lambda event: _participant(event, request.user))
        require_registration_access(event, request.user)
        return paginated(request, EventHelpType.objects.filter(event=event).order_by("priority", "pk"),
            lambda row: {"key": row.key, "label": row.label})
