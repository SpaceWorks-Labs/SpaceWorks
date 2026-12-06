"""Existing booking decisions use their owning services, including all negative states."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.bookings import services
from apps.bookings.exceptions import BookingInvalidTransition
from apps.bookings.models import Booking
from apps.hardware_requests.exceptions import workflow_exception_handler
from apps.operations.cancellation_restore import RestoreRefused
from tests.bookings.route_support_cx11b_g1 import Route, world
from tests.census.discovery_census_D10 import choices
from tests.modules.switch_matrix_object_helpers import response_pair, rolled_back
from tests.census.support_census_D10 import snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.area_bookings]
RULES = {
    "approve_booking": ({"pending"}, "confirmed", "booking.approved"),
    "reject_booking": ({"pending"}, "rejected", "booking.rejected"),
    "cancel_booking": ({"pending", "confirmed"}, "cancelled", "booking.cancelled"),
    "complete_booking": ({"confirmed"}, "completed", "booking.completed"),
    "mark_no_show": ({"confirmed"}, "no_show", "booking.no_show_marked"),
}


@pytest.mark.parametrize("operation", sorted(RULES))
def test_booking_decision_from_every_model_choice(operation):
    w = world(Route("admin-booking-approve"), False)
    allowed, destination, action = RULES[operation]
    for state in choices(Booking):
        with rolled_back():
            future = operation in {"approve_booking", "reject_booking", "cancel_booking"}
            start = timezone.now() + timedelta(days=3 if future else -3)
            Booking.objects.filter(pk=w.booking.pk).update(status=state, starts_at=start,
                ends_at=start + timedelta(hours=1), calendar_sequence=0)
            w.booking.refresh_from_db()
            before, audits = snapshot(), AuditLog.objects.count()
            kwargs = {"actor": w.actor}
            if operation in {"reject_booking", "cancel_booking"}:
                kwargs["reason"] = "D10 decision"
            function = getattr(services, operation)
            if state not in allowed:
                with pytest.raises(BookingInvalidTransition) as failure:
                    function(w.booking, **kwargs)
                assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "booking_status_conflict")
                assert snapshot() == before, (operation, state)
                assert AuditLog.objects.count() == audits
                continue
            result = function(w.booking, **kwargs)
            saved = Booking.objects.get(pk=w.booking.pk)
            assert (result.pk, saved.status, saved.calendar_sequence) == (w.booking.pk, destination, 1)
            # service_payments.charged_quote audits approval's previously unfrozen price.
            actions = [action] + (["booking.price_quoted_at_approval"] if operation == "approve_booking" else [])
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == actions
            if operation == "cancel_booking":
                assert saved.status_before_cancel == state
                assert saved.cancelled_at is not None
            after = snapshot()
            with pytest.raises(BookingInvalidTransition) as failure:
                function(saved, **kwargs)
            assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "booking_status_conflict")
            assert snapshot() == after


@pytest.mark.parametrize("previous,mode", [("pending", "approve"), ("confirmed", "instant")])
def test_restore_from_every_booking_choice(previous, mode):
    w = world(Route("admin-booking-approve"), False)
    type(w.room).objects.filter(pk=w.room.pk).update(approval_mode=mode)
    for status in choices(Booking):
        with rolled_back():
            Booking.objects.filter(pk=w.booking.pk).update(status=status, status_before_cancel=previous,
                cancelled_at=timezone.now(), calendar_sequence=0)
            w.booking.refresh_from_db()
            before, audits = snapshot(), AuditLog.objects.count()
            if status != "cancelled":
                with pytest.raises(RestoreRefused) as failure:
                    services.restore_booking(w.booking, actor=w.actor)
                assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "not_cancelled")
                assert snapshot() == before
                assert AuditLog.objects.count() == audits
                continue
            result = services.restore_booking(w.booking, actor=w.actor)
            saved = Booking.objects.get(pk=w.booking.pk)
            assert (result.pk, saved.status, saved.cancelled_at, saved.status_before_cancel,
                    saved.calendar_sequence) == (w.booking.pk, previous, None, "", 1)
            assert list(AuditLog.objects.order_by("pk").values_list("action", flat=True)[audits:]) == ["booking.restored"]
            after = snapshot()
            with pytest.raises(RestoreRefused) as failure:
                services.restore_booking(saved, actor=w.actor)
            assert response_pair(workflow_exception_handler(failure.value, {})) == (409, "not_cancelled")
            assert snapshot() == after
