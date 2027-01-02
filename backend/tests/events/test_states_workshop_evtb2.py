"""EVT-GAP-B2 states cells for the workshop machine routes: link POST, unlink DELETE and replacement POST, on a PUBLISHED, a
COMPLETED and a CANCELLED event (decisions 1123, 1150, 1172; the desk and workshop admission fixes are REGRESS-EVT, regev-4).

Contract (`machine_booking_links`, `booking_decision_replacement.replaceable`): only a draft or published event takes a NEW link
or a replacement, so a completed and a cancelled event answer 409 `workshop_machine_conflict` with code `not_linkable` (link) or
`replacement_not_allowed` (replacement) and write nothing. Ending a link reads no event status: DELETE answers 200
`unlinked: true` and sets `unlinked_at` in every state. Live proofs: test_event_workshop_machines.py.
"""
import pytest
from django.urls import reverse

from apps.bookings import services_bookings
from apps.bookings.staff_price_confirmation import preview
from apps.events.models import Event
from apps.events.models_machine_booking_link import EventMachineBookingLink
from tests.encryption.conftest import enabled_encryption
from tests.events.test_event_workshop_machines import book, client_for, link, url, world

pytestmark = pytest.mark.django_db(transaction=True)
STATES = ["published", "completed", "cancelled"]


def _set(event, status):
    Event.objects.filter(pk=event.pk).update(status=status)


@pytest.mark.parametrize("status", STATES)
def test_a_workshop_machine_is_linked_only_while_the_event_is_open(status):
    maker, staff, member, event, _kinds, times = world("evtb2-wl-" + status)
    booking = book(times[0], member, event)
    _set(event, status)
    response = link(client_for(staff), maker, event, booking.pk)
    if status == "published":
        assert response.status_code == 201, response.data
        assert EventMachineBookingLink.objects.filter(event=event, booking=booking, unlinked_at__isnull=True).count() == 1
    else:
        assert (response.status_code, response.data["code"]) == (409, "not_linkable"), response.data
        assert not EventMachineBookingLink.objects.filter(event=event).exists()


@pytest.mark.parametrize("status", STATES)
def test_a_workshop_machine_link_ends_in_every_event_state(status):
    maker, staff, member, event, _kinds, times = world("evtb2-wu-" + status)
    booking = book(times[0], member, event)
    _set(event, "published")
    client = client_for(staff)
    link_id = link(client, maker, event, booking.pk).data["link_id"]
    _set(event, status)
    path = reverse("admin-event-workshop-machine-link", kwargs={"makerspace_id": maker.pk, "event_id": event.pk, "link_id": link_id})
    response = client.delete(path)
    assert response.status_code == 200 and response.data["unlinked"] is True, response.data
    assert EventMachineBookingLink.objects.get(pk=link_id).unlinked_at is not None


@pytest.mark.parametrize("status", STATES)
def test_a_cancelled_machine_booking_is_replaced_only_while_the_event_is_open(status):
    maker, staff, member, event, _kinds, times = world("evtb2-wr-" + status)
    booking = book(times[0], member, event)
    _set(event, "published")
    client = client_for(staff)
    link_id = link(client, maker, event, booking.pk).data["link_id"]
    with enabled_encryption():
        services_bookings.cancel_booking(booking, actor=staff)
        shown = preview(times[1], member, booking.starts_at, booking.ends_at)
    _set(event, status)
    path = reverse("admin-event-workshop-machine-replacement", kwargs={"makerspace_id": maker.pk, "event_id": event.pk, "link_id": link_id})
    with enabled_encryption():
        response = client.post(path, {
            "expected_booking_id": booking.pk, "space_id": times[1].pk, "member_id": member.pk,
            "starts_at": booking.starts_at.isoformat(), "ends_at": booking.ends_at.isoformat(),
            "price_confirmation": shown["price_confirmation"]}, format="json")
    if status == "published":
        assert response.status_code == 201, response.data
    else:
        assert (response.status_code, response.data["code"]) == (409, "replacement_not_allowed"), response.data
