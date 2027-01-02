"""Lane MACH (B4, second batch): each booking refusal code is reached from its real state and asserted exactly."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.bookings import services
from apps.bookings.exceptions import BookingInvalidTransition
from apps.bookings.models import Booking
from apps.bookings.models_departure import DepartureSource
from apps.hardware_requests.exceptions import workflow_exception_handler
from tests.bookings.arrival_helpers import world

pytestmark = pytest.mark.django_db


def _code(exc):
    response = workflow_exception_handler(exc, {})
    assert response.status_code == 409 and response.data["detail"]
    return response.data["code"]


def _refused(call):
    with pytest.raises(BookingInvalidTransition) as refused:
        call()
    return _code(refused.value)


def _set(w, **fields):
    Booking.objects.filter(pk=w.booking.pk).update(**fields)
    w.booking.refresh_from_db()
    return w.booking


def _features(w, *keys):
    w.tenant.enabled_features = sorted(set(w.tenant.enabled_features) | set(keys))
    w.tenant.save(update_fields=["enabled_features"])


def test_arrival_outside_the_window_is_arrival_window_closed():
    from apps.bookings.services_arrival import confirm_arrival
    w = world("b4b-arrive")
    assert _refused(lambda: confirm_arrival(w.resource, w.credential, actor=w.scanner)) == "arrival_window_closed"


def test_departure_codes():
    from apps.bookings.services_departure import record_departure
    w = world("b4b-depart")
    assert _refused(lambda: record_departure(w.booking, actor=w.scanner, outcome="all_good")) == "departure_window_closed"
    assert _refused(lambda: record_departure(w.booking, actor=w.scanner, outcome="all_good",
                                             source=DepartureSource.MEMBER)) == "departure_owner_only"
    booking = _set(w, departed_at=timezone.now())
    assert _refused(lambda: record_departure(booking, actor=w.scanner, outcome="all_good")) == "departure_recorded"


def test_completing_a_booking_that_has_not_ended_is_booking_not_ended():
    w = world("b4b-notended")
    assert _refused(lambda: services.complete_booking(w.booking, actor=w.manager)) == "booking_not_ended"


def test_member_cancel_codes():
    w = world("b4b-cancel")
    assert _refused(lambda: services.cancel_booking(w.booking, actor=w.scanner, member_cancel=True)) == "cancel_owner_only"
    w.resource.cancellation_cutoff_hours = 24
    w.resource.save(update_fields=["cancellation_cutoff_hours"])
    soon = timezone.now() + timedelta(hours=1)
    booking = _set(w, starts_at=soon, ends_at=soon + timedelta(hours=1))
    assert _refused(lambda: services.cancel_booking(booking, actor=w.owner, member_cancel=True)) == "cancel_cutoff_passed"


def test_reschedule_before_the_cutoff_and_a_revoked_member():
    from apps.bookings.services_reschedule import reschedule_booking
    from apps.makerspaces.models import MakerspaceMembership
    w = world("b4b-resched")
    w.resource.cancellation_cutoff_hours = 24
    w.resource.save(update_fields=["cancellation_cutoff_hours"])
    booking = Booking.objects.get(pk=w.booking.pk)
    booking.starts_at = timezone.now() + timedelta(hours=2)
    booking.ends_at = booking.starts_at + timedelta(hours=1)
    assert _refused(booking.save) == "reschedule_before_cutoff"
    MakerspaceMembership.objects.filter(makerspace=w.tenant, user=w.owner).update(status="revoked")
    later = w.booking.starts_at + timedelta(days=1)
    assert _refused(lambda: reschedule_booking(w.booking, actor=w.owner, starts_at=later,
                                               ends_at=later + timedelta(hours=1))) == "member_revoked"


def test_booking_owner_inactive_booking_not_editable_and_space_mismatch():
    from apps.bookings.services_staff_edit import edit_booking_details, move_locked_booking
    from apps.bookings.services_bookings import _locked_booking
    from tests.bookings.test_services import make_space
    w = world("b4b-owner")
    _features(w, "bookings.staff_tools")
    ownerless = _set(w, member=None)
    later = ownerless.starts_at + timedelta(days=1)
    assert _refused(lambda: move_locked_booking(w.resource, ownerless, actor=w.manager, starts_at=later,
                                                ends_at=later + timedelta(hours=1), now=timezone.now())) == "booking_owner_inactive"
    cancelled = _set(w, status="cancelled")
    assert _refused(lambda: edit_booking_details(cancelled, actor=w.manager, note="x")) == "booking_not_editable"
    other = make_space(makerspace=w.tenant)
    stale = Booking.objects.get(pk=w.booking.pk)
    stale.space_id = other.pk
    assert _refused(lambda: _locked_booking(stale)) == "booking_space_mismatch"


def test_a_terminal_booking_cannot_be_reopened_and_an_ended_one_cannot_be_approved():
    w = world("b4b-terminal")
    booking = Booking.objects.get(pk=_set(w, status="completed").pk)
    booking.status = "confirmed"
    assert _refused(booking.save) == "booking_terminal"
    past = timezone.now() - timedelta(days=2)
    pending = _set(w, status="pending", starts_at=past, ends_at=past + timedelta(hours=1))
    assert _refused(lambda: services.approve_booking(pending, actor=w.manager)) == "booking_ended"


def test_pass_codes():
    from apps.bookings.services_passes import booking_pass
    w = world("b4b-pass")
    _features(w, "bookings.passes")
    assert _refused(lambda: booking_pass(w.booking, actor=w.scanner, scanner=True)) == "arrival_required_for_pass"
    booking = _set(w, arrived_at=timezone.now(), status="cancelled")
    assert _refused(lambda: booking_pass(booking, actor=w.scanner, scanner=True)) == "pass_status_ineligible"


def test_replacement_codes():
    from apps.bookings.services_replacement import replace_booking
    w = world("b4b-replace")
    args = dict(space=w.resource, member=w.owner, starts_at=w.booking.starts_at, ends_at=w.booking.ends_at,
                actor=w.manager, price_confirmation=None)
    assert _refused(lambda: replace_booking(w.booking, **args)) == "replacement_status_ineligible"
    booking = _set(w, status="cancelled")
    Booking.objects.create(space=w.resource, name="R", email="r@example.com", phone="1", status="confirmed",
                           starts_at=booking.starts_at, ends_at=booking.ends_at, replaces=booking)
    assert _refused(lambda: replace_booking(booking, **args)) == "booking_already_replaced"
