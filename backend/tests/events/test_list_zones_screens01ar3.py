"""screens-01a-r3 F2: every list of events that staff read answers each event's own zone (no database needed)."""
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from apps.events import event_authority, loan_context_services, views_admin_organized_attendance, views_registration_queue
from apps.events.models import Event
from apps.events.programme import analytics_extras, analytics_org
from apps.events.programme.analytics_serializers import SeriesTurnoutSerializer
from apps.events.programme.views_insights import TopEventSerializer
from apps.events.views_loan_context import EventContextResponse
from apps.inventory import public_stats_events
from apps.inventory.public_stats_serializers import PublicStatsEventCardSerializer
from apps.makerspaces.models import Makerspace
from apps.presence import related
from apps.presence.serializers_related import RelatedEventSerializer

ZONE = "Asia/Kolkata"
AT = datetime(2027, 1, 15, 20, 30, tzinfo=UTC)


class Rows(list):
    """A list that answers the queryset calls these reads make."""

    def _same(self, *_args, **_kwargs):
        return self

    filter = annotate = order_by = select_related = _same

    def __getitem__(self, key):
        found = super().__getitem__(key)
        return Rows(found) if isinstance(key, slice) else found


def _event(**extra):
    event = Event(pk=7, title="Night market", starts_at=AT, ends_at=AT, timezone_name=ZONE, status="published",
                  makerspace=Makerspace(pk=3, name="North"), makerspace_id=3)
    for name, value in extra.items():
        setattr(event, name, value)
    return event


def test_a_waiting_registration_names_its_events_zone():
    row = SimpleNamespace(id=1, status="waitlisted", created_at=AT, name="Ana", event=_event(capacity=4))
    assert views_registration_queue.RegistrationQueueRowSerializer(row).data["event"]["timezone_name"] == ZONE


def test_organized_attendance_names_each_events_zone(monkeypatch):
    rows = Rows([_event(registered_count=2, attended_count=1)])
    monkeypatch.setattr(event_authority, "organized_events_for", lambda *_args: rows)
    answer = views_admin_organized_attendance.OrganizedEventAttendanceView().get(SimpleNamespace(user=None))
    assert answer.data["results"][0]["timezone_name"] == ZONE


def test_insights_and_series_turnout_name_each_events_zone(monkeypatch):
    monkeypatch.setattr(analytics_org, "returning_share", lambda _window: {})
    top = analytics_org.hosted_insights(Rows([_event(attended_count=9)]), now=AT)["top_events"]
    assert TopEventSerializer(top, many=True).data[0]["timezone_name"] == ZONE
    monkeypatch.setattr(event_authority, "events_for", lambda *_args: Rows([_event(registered=3, attended=2)]))
    turnout = analytics_extras.series_turnout(_event(series_id=5), actor=object())
    assert SeriesTurnoutSerializer(turnout, many=True).data[0]["timezone_name"] == ZONE


def test_the_loans_linked_event_names_its_zone(monkeypatch):
    monkeypatch.setattr(loan_context_services, "_event", lambda *_args: _event())
    monkeypatch.setattr(event_authority, "can", lambda *_args, **_more: False)
    link = SimpleNamespace(makerspace_id=3, active=True, event_id=7, participant_registration_id=None, revision=1)
    answer = loan_context_services._view(None, SimpleNamespace(makerspace_id=3), link, None)
    assert answer["timezone_name"] == ZONE and "timezone_name" in EventContextResponse().fields


def test_the_event_beside_a_check_in_names_its_zone(monkeypatch):
    monkeypatch.setattr(related, "module_enabled", lambda *_args: True)
    monkeypatch.setattr(event_authority, "can", lambda *_args, **_more: True)
    session = SimpleNamespace(event_registration=SimpleNamespace(event=_event(), status="attended"))
    answer = related._event(None, SimpleNamespace(pk=3), session)
    assert RelatedEventSerializer(answer).data["timezone_name"] == ZONE


def test_the_public_numbers_page_names_each_events_zone(monkeypatch):
    monkeypatch.setattr(public_stats_events, "public_surface_available", lambda _key: True)
    monkeypatch.setattr(public_stats_events, "module_enabled", lambda *_args: True)
    upcoming = MagicMock()
    upcoming.select_related.return_value = upcoming
    upcoming.__getitem__.return_value = [_event(public_token=uuid4())]
    for name, value in {"listed_upcoming": lambda _space: upcoming, "_listed": MagicMock(), "in_window": MagicMock(),
                        "suppressed": lambda _count: None, "_cover": lambda _event: None}.items():
        monkeypatch.setattr(public_stats_events, name, value)
    monkeypatch.setattr("apps.events.models.EventRegistration.objects", MagicMock())
    card = public_stats_events.events_section(None, None)["upcoming"][0]
    assert PublicStatsEventCardSerializer(card).data["timezone_name"] == ZONE
