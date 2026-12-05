"""Lane MACH (B4): every booking refusal carries its own typed 409 code, so the UI can word each in plain copy."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.bookings import services
from apps.bookings.exceptions import BookingInvalidTransition
from apps.bookings.models import Booking
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.machines.test_flow_audit_mach import _bookable

pytestmark = pytest.mark.django_db


def _code(exc):
    response = workflow_exception_handler(exc, {})
    assert response.status_code == 409
    assert response.data["detail"]
    return response.data["code"]


def _booking(space, *, status="confirmed", hours=48):
    start = timezone.now() + timedelta(hours=hours)
    return Booking.objects.create(space=space, name="Ada", email="a@example.com", phone="1", status=status,
                                  starts_at=start, ends_at=start + timedelta(hours=1))


def test_reschedule_after_the_cutoff_is_reschedule_cutoff_passed():
    _, _, space = _bookable("b4-cutoff")
    space.cancellation_cutoff_hours = 24
    space.save(update_fields=["cancellation_cutoff_hours"])
    booking = _booking(space, hours=1)
    booking.starts_at += timedelta(hours=1)
    booking.ends_at += timedelta(hours=1)
    with pytest.raises(BookingInvalidTransition) as refused:
        booking.save()
    assert _code(refused.value) == "reschedule_cutoff_passed"


def test_reschedule_with_a_recorded_arrival_is_arrival_recorded():
    _, _, space = _bookable("b4-arrival")
    booking = _booking(space)
    Booking.objects.filter(pk=booking.pk).update(arrived_at=timezone.now())
    booking.refresh_from_db()
    booking.starts_at += timedelta(hours=1)
    booking.ends_at += timedelta(hours=1)
    with pytest.raises(BookingInvalidTransition) as refused:
        booking.save()
    assert _code(refused.value) == "arrival_recorded"


def test_editing_an_inactive_space_is_space_inactive_and_deactivating_twice_is_space_already_inactive():
    actor, _, space = _bookable("b4-inactive")
    services.deactivate_space(space, actor=actor)
    space.refresh_from_db()
    with pytest.raises(BookingInvalidTransition) as edit:
        services.update_space(space, actor=actor, name="Renamed")
    assert _code(edit.value) == "space_inactive"
    with pytest.raises(BookingInvalidTransition) as again:
        services.deactivate_space(space, actor=actor)
    assert _code(again.value) == "space_already_inactive"


def test_cancelling_a_cancelled_booking_is_booking_status_conflict():
    actor, _, space = _bookable("b4-status")
    booking = _booking(space, status="cancelled")
    with pytest.raises(BookingInvalidTransition) as refused:
        services.cancel_booking(booking, actor=actor)
    assert _code(refused.value) == "booking_status_conflict"


def test_an_uncoded_refusal_keeps_the_generic_code():
    assert _code(BookingInvalidTransition("x")) == "invalid_transition"
