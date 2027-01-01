"""One person's calendar retires every cancelled item, whichever calendar it came from (security summary, row 4)."""
import pytest
from icalendar import Calendar

from apps.bookings.services_transitions import cancel_booking
from apps.events.calendar_feed_combined import render_combined_calendar
from apps.events.models import Event
from tests.bookings.test_member_booking_api import book, setup
from tests.events.checkin_helpers import make_event, register

pytestmark = [pytest.mark.django_db, pytest.mark.area_events, pytest.mark.area_bookings]


def _statuses(space, user):
    rows = Calendar.from_ical(render_combined_calendar(space, user)).walk("VEVENT")
    return {str(row["UID"]): str(row["STATUS"]) for row in rows}


def test_a_cancelled_booking_and_a_cancelled_event_both_show_cancelled_under_the_same_uid():
    space, room, user, _client = setup("calendar-cancel-across")
    space.enabled_modules = sorted({*space.enabled_modules, "events"})
    space.save(update_fields=["enabled_modules", "updated_at"])
    booking = book(room, user)
    event = make_event(space)
    register(event, user)
    uids = {f"booking-{booking.public_token}@spaceworks", f"event-{event.calendar_uid}@spaceworks"}
    before = _statuses(space, user)
    assert set(before) == uids and "CANCELLED" not in before.values()
    cancel_booking(booking, actor=user, member_cancel=True)
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED)
    assert _statuses(space, user) == {uid: "CANCELLED" for uid in uids}
