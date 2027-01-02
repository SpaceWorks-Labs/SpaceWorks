"""screens-01a-r4 F2: invitations to another space's events name the event's own zone (no database needed)."""
from datetime import UTC, datetime
from types import SimpleNamespace

from apps.events.models import Event
from apps.events.serializers_collaborators import EventCollaborationInboxSerializer
from apps.events.serializers_series_collaboration import SeriesCollaborationInboxSerializer
from apps.makerspaces.models import Makerspace

AT = datetime(2027, 1, 15, 20, 30, tzinfo=UTC)
HOST = Makerspace(pk=3, name="North", slug="north")


class Occurrences:
    """Answers `values_list(...).first()` from unsaved events, for exactly the columns asked for."""

    def __init__(self, *events):
        self.events, self.reads = events, 0

    def _same(self, *_args, **_kwargs):
        return self

    filter = order_by = _same

    def values_list(self, *names):
        self.reads += 1
        rows = [tuple(getattr(event, name) for name in names) for event in self.events]
        return SimpleNamespace(first=lambda: rows[0] if rows else None)


def _invitation(occurrences):
    series = SimpleNamespace(title="Welding course", makerspace=HOST, occurrences=occurrences)
    return SimpleNamespace(pk=11, id=11, series_id=4, series=series, status="invited", created_at=AT, responded_at=None)


def test_a_series_invitation_names_the_zone_of_its_next_date():
    dates = Occurrences(Event(starts_at=AT, timezone_name="Asia/Kolkata"))
    answer = SeriesCollaborationInboxSerializer([_invitation(dates)], many=True).data[0]
    assert (answer["next_occurrence_at"], answer["timezone_name"]) == (AT, "Asia/Kolkata")
    assert dates.reads == 1


def test_a_series_invitation_without_a_next_date_names_no_zone():
    answer = SeriesCollaborationInboxSerializer(_invitation(Occurrences())).data
    assert (answer["next_occurrence_at"], answer["timezone_name"]) == (None, None)


def test_an_event_invitation_names_the_events_zone():
    event = Event(pk=7, title="Solder night", starts_at=AT, ends_at=AT, timezone_name="Asia/Kolkata", makerspace=HOST)
    row = SimpleNamespace(id=7, event_id=7, event=event, status="invited", created_at=AT, responded_at=None)
    assert EventCollaborationInboxSerializer(row).data["timezone_name"] == "Asia/Kolkata"
