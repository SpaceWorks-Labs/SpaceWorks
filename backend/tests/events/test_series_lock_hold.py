"""How long creating an event series holds the space lock: queries per date, with few and many events.

A series makes at most 48 future dates (`MAX_FUTURE_OCCURRENCES`). The ceiling is an upper bound for one
date as read from the code (event, authority, tickets, audit); tighten it once PostgreSQL has shown it."""
from datetime import time, timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.events import services_series
from apps.events.models import Event
from apps.events.services_recurrence import MAX_FUTURE_OCCURRENCES
from tests.events.test_event_series import make_manager, make_space
from tests.support.lock_meter import space_lock_meter

pytestmark = pytest.mark.django_db(transaction=True)

EXISTING, CEILING_PER_DATE = 300, 60


def test_a_year_of_weekly_events_costs_the_same_per_date_however_many_events_exist(settings, capsys):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space = make_space("series-lock-hold")
    actor = make_manager(space)

    def series(title):
        with space_lock_meter() as meter:
            _, created = services_series.create_series(
                makerspace=space, actor=actor, title=title, recurrence_timezone="UTC",
                dtstart_local_date=(timezone.now() + timedelta(days=1)).date(), dtstart_local_time=time(10),
                recurrence_rule="FREQ=WEEKLY", duration_minutes=60)
        assert len(created) >= MAX_FUTURE_OCCURRENCES
        return meter, len(created)

    empty, empty_dates = series("Open studio")
    for index in range(EXISTING):
        start = timezone.now() + timedelta(days=index + 1)
        Event.objects.create(makerspace=space, created_by=actor, title=f"Earlier {index}",
                             starts_at=start, ends_at=start + timedelta(hours=1))
    full, dates = series("Second studio")

    per_date, when_empty = full.queries / dates, empty.queries / empty_dates
    with capsys.disabled():
        print(f"\nLOCK-HOLD event-series dates={dates} existing={EXISTING + empty_dates} "
              f"queries/date={per_date:.1f} (empty space {when_empty:.1f}) seconds_held={full.seconds_held:.2f}")
    assert per_date <= CEILING_PER_DATE
    assert per_date <= when_empty + 1
