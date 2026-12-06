"""EVT-CITE: replacing a linked reservation (`admin-event-booking-replacement` POST) when the event is closed.

`booking_decision_replacement.replaceable` allows a replacement only while the event is a draft or published. A
completed and a cancelled event therefore answer 409 `replacement_not_allowed` even though the original reservation was
rejected (the replaceable state), and nothing is created: no booking, no debt. The live proof is
`test_booking_decision_replacement.py::test_rejected_reservation_is_replaced_through_normal_admission_and_keeps_the_link`
(decision 1172: states are observed and pinned exactly).
"""
import pytest

from apps.bookings import services_bookings
from apps.bookings.models import Booking
from apps.events.models import Event
from apps.payments.models import Payment
from tests.encryption.conftest import enabled_encryption
from tests.events.test_booking_decision_replacement import body, linked, replace

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("status", ["completed", "cancelled"])
def test_a_rejected_reservation_is_not_replaced_once_the_event_is_closed(status):
    maker, staff, member, event, room, original, decision, client = linked("evc-replace-" + status)
    with enabled_encryption():
        services_bookings.reject_booking(original, actor=staff, reason="Room double booked")
    Event.objects.filter(pk=event.pk).update(status=status)
    data = body(room, member, original)
    before = (Booking.objects.count(), Payment.objects.filter(makerspace=maker).count())
    response = replace(client, maker, event, data)
    assert response.status_code == 409, response.data
    assert response.data["code"] == "replacement_not_allowed", response.data
    assert (Booking.objects.count(), Payment.objects.filter(makerspace=maker).count()) == before
    decision.refresh_from_db()
    assert decision.booking_id == original.pk
