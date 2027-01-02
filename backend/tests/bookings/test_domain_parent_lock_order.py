from datetime import timedelta

import pytest
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from apps.bookings.models import BookableSpace, Booking, BookingBroadcast
from apps.bookings.services_broadcasts import locked_space
from apps.makerspaces.guards import SurfaceOff
from tests.bookings.bk_d_helpers import fixture, reserve
from tests.bookings.staff_grant_helpers import client_for
from tests.lock_order_tracker import assert_parent_order, track_lock_order

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_bookings]


def test_booking_and_broadcast_lock_makerspace_before_resource(monkeypatch):
    space, _, sender, resource, _, member, first = fixture(monkeypatch, slug="lock-order-booking")
    starts_at = first.ends_at + timedelta(hours=2)
    with track_lock_order() as traces:
        booking = reserve(resource, member, starts_at)
    assert (booking.space_id, booking.status) == (resource.pk, Booking.Status.CONFIRMED)
    assert_parent_order(traces, BookableSpace)

    url = reverse("admin-booking-broadcasts", args=[resource.pk])
    api = client_for(sender)
    with track_lock_order() as traces:
        response = api.post(url, {"subject": "Notice", "body": "Hi",
                                  "window_end": (timezone.now() + timedelta(days=2)).isoformat()}, format="json")
    assert (response.status_code, response.data.get("code")) == (201, None), response.data
    assert BookingBroadcast.objects.get(pk=response.data["id"], space=resource).status == "draft"
    assert_parent_order(traces, BookableSpace)

    # A request that passed admission just before uninstall still rechecks the locked tenant.
    space.enabled_modules = [key for key in space.enabled_modules if key != "bookings"]
    space.save(update_fields=["enabled_modules"])
    with track_lock_order() as traces, pytest.raises(SurfaceOff) as refused:
        reserve(resource, member, starts_at + timedelta(hours=2))
    assert (refused.value.status_code, refused.value.detail["code"]) == (404, "module_disabled")
    assert_parent_order(traces, BookableSpace)
    with track_lock_order() as traces, pytest.raises(SurfaceOff) as refused, transaction.atomic():
        locked_space(resource)
    assert (refused.value.status_code, refused.value.detail["code"]) == (404, "module_disabled")
    assert_parent_order(traces, BookableSpace)
    assert Booking.objects.filter(space=resource).count() == 2
