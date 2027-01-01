"""How long a recurring series holds the space lock: queries per date and for a year as a whole.

Notices are sent after the series commits; while they ran under the lock one date cost 355 queries on PostgreSQL
(CI run 53120965443). With one stored notice job per date it is 88 on the SQLite harness, mostly the re-check of the space
locks, admission and audit; tighten the ceilings to the printed numbers once a PostgreSQL run has shown them."""
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.bookings.services_recurrence import create_recurring_bookings
from tests.bookings.test_booking_limits_cx7_p4b import setup
from tests.support.lock_meter import space_lock_meter

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_bookings]

DATES, EXISTING, CEILING_PER_DATE = 52, 300, 100
CEILING_SERIES = DATES * CEILING_PER_DATE  # the whole year of weekly dates under one lock


def _series_room(settings):
    settings.MANAGED_PLANS_ENABLED = False
    space, staff, room, member, _, _ = setup("staff", "bookings")
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.recurring"})
    space.resource_limit_overrides = {}
    space.save(update_fields=["enabled_features", "resource_limit_overrides"])
    BookableSpace.objects.filter(pk=room.pk).update(max_booking_advance_days=500)
    room.refresh_from_db()
    return staff, room, member


def test_a_series_sends_its_notices_after_the_space_is_released(settings, monkeypatch):
    from apps.integrations import fanout_jobs

    staff, room, member = _series_room(settings)
    run, ran_under_lock = fanout_jobs.run, []

    def watched(envelope):
        ran_under_lock.append(connection.in_atomic_block)
        return run(envelope)

    monkeypatch.setattr(fanout_jobs, "run", watched)
    start = timezone.now() + timedelta(days=2)
    create_recurring_bookings(room, actor=staff, member=member, count=3,
                              starts_at=start, ends_at=start + timedelta(hours=1))
    assert ran_under_lock == [False, False, False]


def test_a_year_of_weekly_bookings_costs_the_same_per_date_however_many_bookings_exist(settings, capsys):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    staff, room, member = _series_room(settings)
    first = timezone.now() + timedelta(days=2)

    def series(offset_hours):
        start = first + timedelta(hours=offset_hours)
        with space_lock_meter() as meter:
            rows = create_recurring_bookings(room, actor=staff, member=member, count=DATES,
                                             starts_at=start, ends_at=start + timedelta(hours=1))
        assert [row["detail"] for row in rows if row["booking_id"] is None] == []
        return meter

    empty = series(0)
    for index in range(EXISTING):
        start = first + timedelta(days=index, hours=5)
        Booking.objects.create(space=room, name="Earlier", email="earlier@example.test", status="confirmed",
                               starts_at=start, ends_at=start + timedelta(hours=1))
    full = series(2)

    per_date, when_empty = full.queries / DATES, empty.queries / DATES
    with capsys.disabled():
        print(f"\nLOCK-HOLD bookings dates={DATES} existing={DATES + EXISTING} queries/date={per_date:.1f} "
              f"(empty room {when_empty:.1f}) seconds_held={full.seconds_held:.2f}")
    assert per_date <= CEILING_PER_DATE
    assert full.queries <= CEILING_SERIES
    assert per_date <= when_empty + 1
