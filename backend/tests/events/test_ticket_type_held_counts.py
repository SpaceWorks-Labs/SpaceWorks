"""B03 r2 F8: a seat that is paid but not claimed yet is taken."""
import pytest

from apps.events.models import EventOrder
from apps.events.serializers_ticketing import TicketSerializer

from .test_checkout_holds import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db


def test_a_paid_order_with_an_unclaimed_seat_counts_it(django_capture_on_commit_callbacks):
    _space, event, staff, ticket = ticketed_event(amount=10, capacity=40)
    place(verified("buyer"), event, [{"ticket_type_id": ticket.pk, "quantity": 2}])
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(order_payment(EventOrder.objects.get()), staff)
    data = TicketSerializer(ticket).data
    assert data["registration_count"] == 2 and data["has_registrations"] is True
