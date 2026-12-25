"""screens-01a-r4 F1: a member's own event list answers each event's own zone (no database needed)."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

from django.utils import timezone

from apps.events import member_history
from apps.events.models import Event, EventRegistration
from apps.makerspaces import member_activity_service, models as space_models
from apps.makerspaces.member_activity_serializers import MemberEventRegistrationActivitySerializer
from apps.makerspaces.models import Makerspace


class Registrations(list):
    """A list that answers the queryset calls of the read and keeps the columns it loads."""

    loaded = ()

    def _same(self, *_args, **_kwargs):
        return self

    select_related = prefetch_related = annotate = order_by = filter = _same

    def only(self, *names):
        Registrations.loaded = names
        return self


def test_the_members_registration_row_names_the_events_zone(monkeypatch):
    start = timezone.now() + timedelta(days=9)
    event = Event(pk=7, title="Night market", starts_at=start, ends_at=start, timezone_name="Asia/Kolkata",
                  status="published", makerspace_id=3)
    event._state.fields_cache["feedback_survey"] = None
    row = EventRegistration(pk=5, event=event, status="waitlisted")
    row.waitlist_position = 1
    row._prefetched_objects_cache = {"feedback_responses": []}
    monkeypatch.setattr(member_history, "registrations_for_space", lambda *_args: Registrations([row]))
    none = MagicMock()
    none.filter.return_value = none
    none.values_list.return_value = []
    monkeypatch.setattr(space_models.MakerspaceWaiver, "objects", none)
    monkeypatch.setattr(member_activity_service.MakerspaceMembership, "objects", none)

    answer = member_activity_service._event_registrations(Makerspace(pk=3), SimpleNamespace(pk=1))

    assert MemberEventRegistrationActivitySerializer(answer, many=True).data[0]["timezone_name"] == "Asia/Kolkata"
    # Loaded with the row: a deferred column would cost one more query for every registration.
    assert "event__timezone_name" in Registrations.loaded
