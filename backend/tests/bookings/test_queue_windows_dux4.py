"""DEEP-UX-4: the bookings queue's time windows, search and per-status counts."""

from datetime import timedelta

import pytest
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking
from tests.return_helpers import authenticated_client, make_member, make_space, make_user
from tests.test_warranty import enable_modules

pytestmark = pytest.mark.django_db


def world(slug="dux4-bookings"):
    tenant = make_space(slug)
    enable_modules(tenant, "bookings")
    room = BookableSpace.objects.create(makerspace=tenant, name="Studio", is_public=True)
    manager = make_member(f"{slug}-sm", tenant)
    return tenant, room, authenticated_client(manager)


def book(room, hours_from_now, status=Booking.Status.CONFIRMED, **extra):
    start = timezone.now() + timedelta(hours=hours_from_now)
    return Booking.objects.create(space=room, name="Ada", email="ada@example.com", phone="1", status=status,
                                  starts_at=start, ends_at=start + timedelta(hours=1), **extra)


def queue(client, tenant, **params):
    response = client.get(f"/api/v1/admin/makerspaces/{tenant.pk}/bookings/", params)
    assert response.status_code == 200, response.content
    return response.json()


def test_windows_split_upcoming_and_past_and_soonest_first_ordering():
    tenant, room, client = world()
    past = book(room, -48)
    later = book(room, 72)
    soon = book(room, 3)
    upcoming = queue(client, tenant, status="confirmed", window="upcoming")
    assert [row["id"] for row in upcoming["results"]] == [soon.pk, later.pk]
    gone = queue(client, tenant, status="confirmed", window="past", ordering="-starts_at")
    assert [row["id"] for row in gone["results"]] == [past.pk]


def test_status_counts_cover_every_status_under_the_other_filters():
    tenant, room, client = world("dux4-counts")
    book(room, 5, status=Booking.Status.PENDING)
    book(room, 6, status=Booking.Status.PENDING)
    book(room, 7)
    book(room, -30, status=Booking.Status.CANCELLED)
    body = queue(client, tenant, status="pending", window="upcoming")
    assert body["count"] == 2
    assert set(body["status_counts"]) == set(Booking.Status.values)
    assert body["status_counts"]["pending"] == 2
    assert body["status_counts"]["confirmed"] == 1
    assert body["status_counts"]["cancelled"] == 0  # the cancelled booking is in the past window


def test_q_matches_booking_number_or_linked_member_never_encrypted_contact():
    tenant, room, client = world("dux4-search")
    person = make_user("dux4-zebra")
    mine = book(room, 4, member=person)
    other = book(room, 5)
    assert [row["id"] for row in queue(client, tenant, status="all", q="zebra")["results"]] == [mine.pk]
    assert [row["id"] for row in queue(client, tenant, status="all", q=f"#{other.pk}")["results"]] == [other.pk]
    assert queue(client, tenant, status="all", q="ada@example.com")["count"] == 0


def test_invalid_window_is_refused():
    tenant, _room, client = world("dux4-invalid")
    response = client.get(f"/api/v1/admin/makerspaces/{tenant.pk}/bookings/", {"window": "someday"})
    assert response.status_code == 400
