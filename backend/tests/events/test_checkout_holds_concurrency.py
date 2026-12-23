"""L6 G28: two buyers racing for the last seats in two sessions never oversell."""

from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import close_old_connections, connection, connections

from apps.events.models import EventCheckoutHold
from tests.events.orders_helpers import place, ticketed_event, verified

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("events_rail")]


def test_concurrent_holds_have_one_winner():
    space, event, _staff, ticket = ticketed_event(amount=10, capacity=2)
    buyers = [verified("first"), verified("second")]
    barrier = Barrier(2)

    def buy(user):
        close_old_connections()
        try:
            if connection.vendor == "postgresql":
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '5s'")
            barrier.wait(timeout=10)
            return place(user, event, [{"ticket_type_id": ticket.pk, "quantity": 2}]).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(buy, buyers, timeout=30))
    assert sorted(statuses) == [201, 409]
    assert sum(hold.seats for hold in EventCheckoutHold.objects.filter(event=event)) == 2
