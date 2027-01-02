"""Line-web-02-r2 F6 (decision 2093): every published booking row carries an opaque, stable `booking_id`."""
from datetime import timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.bookings.serializers_public import public_booking_row_id
from tests.bookings.test_public_api import availability_url, make_booking, make_makerspace, make_space, window


def test_row_id_is_stable_distinct_and_never_the_database_id():
    assert public_booking_row_id(41) == public_booking_row_id(41)
    assert public_booking_row_id(41) != public_booking_row_id(42)
    assert public_booking_row_id(41) != "41" and len(public_booking_row_id(41)) == 24


@pytest.mark.django_db
def test_same_time_bookings_stay_two_rows_and_one_booking_keeps_its_id_across_windows():
    makerspace = make_makerspace("lw02r2-row-id")
    room = make_space(makerspace, "Row id room", show_public_availability=True)
    start = timezone.now() + timedelta(days=2)
    # Admission refuses this overlap; rows written directly stand in for legacy data or event holds.
    first = make_booking(room, "First", starts_at=start)
    second = make_booking(room, "Second", starts_at=start)
    client = APIClient()
    rows = client.get(availability_url(makerspace, room), window()).data["availability"]
    assert [row["booking_id"] for row in rows] == [public_booking_row_id(first.pk), public_booking_row_id(second.pk)]
    assert rows[0]["starts_at"] == rows[1]["starts_at"]
    later = client.get(availability_url(makerspace, room), window(start - timedelta(hours=1), start + timedelta(days=1)))
    assert {row["booking_id"] for row in later.data["availability"]} == {row["booking_id"] for row in rows}
    assert str(first.pk) not in {row["booking_id"] for row in rows}
