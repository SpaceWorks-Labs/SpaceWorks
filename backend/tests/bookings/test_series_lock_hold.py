"""How long a recurring series holds the space lock: queries per date, with few and with many bookings.

The ceiling is the measured cost of one `create_booking` (admission, quota, hours, audit, notices): 354.9 on
PostgreSQL, the same in an empty room and with 352 bookings (CI run 53120965443). It is a fixed cost per date;
the second assertion is the guard against growth with what the room already holds."""
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from apps.bookings.services_recurrence import create_recurring_bookings
from tests.bookings.test_booking_limits_cx7_p4b import setup
from tests.support.lock_meter import space_lock_meter

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_bookings]

DATES, EXISTING, CEILING_PER_DATE = 52, 300, 360


def test_a_year_of_weekly_bookings_costs_the_same_per_date_however_many_bookings_exist(settings, capsys):
    if connection.vendor != "postgresql":
        pytest.skip("Requires PostgreSQL row locks")
    settings.MANAGED_PLANS_ENABLED = False
    space, staff, room, member, _, _ = setup("staff", "bookings")
    space.enabled_features = sorted(set(space.enabled_features) | {"bookings.recurring"})
    space.resource_limit_overrides = {}
    space.save(update_fields=["enabled_features", "resource_limit_overrides"])
    BookableSpace.objects.filter(pk=room.pk).update(max_booking_advance_days=500)
    room.refresh_from_db()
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
    assert per_date <= when_empty + 1
