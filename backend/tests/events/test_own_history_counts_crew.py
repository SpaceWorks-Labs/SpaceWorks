"""B03 r5 F3: a person's own counts match the list under them, crew work included. PostgreSQL."""
import pytest

from apps.events.member_history import history_for_space
from apps.events.models import EventRegistration
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_crewed_attendance_is_counted_and_listed():
    place = space("own-history")
    member = account("own-crew")
    registration(event(place), member)
    EventRegistration.objects.filter(member=member).update(is_crew=True, status="attended")

    history = history_for_space(place, member)

    attended = [row for row in history["registrations"] if row["status"] == "attended"]
    assert history["counts"]["attended"] == len(attended) == 1
