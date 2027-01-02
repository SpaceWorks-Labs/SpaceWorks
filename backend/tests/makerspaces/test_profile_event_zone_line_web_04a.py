"""line-web-04a P2-F4: profile event rows carry the event's own zone.

An account-level profile spans many spaces, so the web can only show an event's calendar day in
the event's zone (WEB-CLASSES 2092) when each row says which zone that is. The first two tests are
database-free; the last reads the real query and needs PostgreSQL.
"""

from types import SimpleNamespace

import pytest

from apps.makerspaces.account_profile_serializers import AttendedEventSerializer
from apps.makerspaces.public_profile_projection import public_event
from apps.makerspaces.public_profile_serializers import PublicEventSerializer


def test_the_attended_event_row_serializes_the_event_zone():
    row = {"id": 4, "title": "Night build", "starts_at": "2026-09-09T18:30:00Z", "space_name": "Lab",
           "timezone_name": "Asia/Kolkata"}
    assert AttendedEventSerializer(row).data["timezone_name"] == "Asia/Kolkata"


def test_the_public_events_history_row_carries_the_event_zone():
    event = SimpleNamespace(title="Night build", starts_at="2026-09-09T18:30:00Z", ends_at="2026-09-09T20:00:00Z",
                            timezone_name="Asia/Kolkata", makerspace=SimpleNamespace(name="Lab"))
    row = public_event(event)
    assert row["timezone_name"] == "Asia/Kolkata"
    assert PublicEventSerializer(row).data["timezone_name"] == "Asia/Kolkata"


@pytest.mark.django_db
def test_recent_attended_events_name_the_event_zone():
    from apps.makerspaces.account_profile_activity import attended_events
    from tests.makerspaces.attendance_helpers import attend, make_space, member

    m = member(make_space())
    registration = attend(m, "Night build")
    registration.event.timezone_name = "Asia/Kolkata"
    registration.event.save(update_fields=["timezone_name"])
    (row,) = attended_events(m.user)["recent"]
    assert row["timezone_name"] == "Asia/Kolkata"
