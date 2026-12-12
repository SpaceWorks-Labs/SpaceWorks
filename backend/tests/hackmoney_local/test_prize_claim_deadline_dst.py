"""Decision 627: the prize claim window is N CALENDAR days in the space's zone, not N elapsed 24 h steps."""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

import pytest

from apps.events.judging.models_options import HackathonProgrammeOptions
from apps.events.judging.models_results import EventResultRevision, ResultAnnouncement, ResultPublicationState
from apps.events.judging.prize_claims import claim_deadline
from tests.events.ticketing_helpers import account, event_space, open_event

pytestmark = pytest.mark.django_db
NEW_YORK = ZoneInfo("America/New_York")


def _announced(published_at, days):
    space = event_space("claim-window")
    space.timezone = "America/New_York"
    space.save(update_fields=["timezone"])
    event = open_event(space)
    HackathonProgrammeOptions.objects.create(event=event, prize_claim_days=days)
    result = EventResultRevision.objects.create(event=event, version=1, algorithm_version="a2", aggregates={},
        content_sha256="d" * 64, created_by=account("claim-window-staff"), finalized_at=published_at)
    announcement = ResultAnnouncement.objects.create(event=event, result=result, published_at=published_at)
    ResultPublicationState.objects.create(event=event, current_announcement=announcement)
    return event


@pytest.mark.parametrize("day,days", [(date(2024, 3, 9), 1), (date(2024, 11, 2), 1), (date(2024, 3, 8), 3), (date(2024, 12, 31), 2)])
def test_claim_deadline_keeps_the_local_wall_time_across_a_clock_change(day, days):
    published = datetime.combine(day, time(12), tzinfo=NEW_YORK).astimezone(dt_timezone.utc)
    expected = datetime.combine(day + timedelta(days=days), time(12), tzinfo=NEW_YORK).astimezone(dt_timezone.utc)
    assert claim_deadline(_announced(published, days)) == expected


def test_no_window_or_no_announcement_means_no_deadline():
    published = datetime(2024, 3, 9, 17, tzinfo=dt_timezone.utc)
    assert claim_deadline(_announced(published, None)) is None
