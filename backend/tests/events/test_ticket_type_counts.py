"""B03 F4: a ticket type's "taken" number counts places, not every row."""
import pytest

from apps.events.models import EventRegistration, EventTicketType
from apps.events.serializers_ticketing import TicketSerializer
from tests.p2_events.helpers import account, event, registration, space

pytestmark = pytest.mark.django_db


def test_cancelled_and_crew_rows_are_not_counted_but_still_lock_the_type():
    row = event(space("ticket-counts"))
    ticket = EventTicketType.objects.create(makerspace=row.makerspace, event=row, name="Standard", capacity=40)
    for index, values in enumerate(({}, {"status": "cancelled"}, {"status": "rejected"})):
        place = registration(row, account(f"tc-{index}"), **values)
        EventRegistration.objects.filter(pk=place.pk).update(ticket_type=ticket)
    crew = registration(row, account("tc-crew"))
    EventRegistration.objects.filter(pk=crew.pk).update(ticket_type=ticket, is_crew=True)
    data = TicketSerializer(ticket).data
    assert data["registration_count"] == 1 and data["has_registrations"] is True
    EventRegistration.objects.filter(ticket_type=ticket, status="registered", is_crew=False).update(status="cancelled")
    data = TicketSerializer(ticket).data
    assert data["registration_count"] == 0 and data["has_registrations"] is True
