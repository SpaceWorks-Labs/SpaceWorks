"""backend-B14-r6 F4: the same open item settled by two people at once is settled once. PostgreSQL."""
import threading
from decimal import Decimal

import pytest
from django.db import connection
from rest_framework.exceptions import NotFound

from apps.audit.models import AuditLog
from apps.payments.price_drop import open_items
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db(transaction=True)


def test_two_settles_at_once_leave_one_row(monkeypatch):
    buyer = verified("buyer")
    space, event, staff, ticket = ticketed_event(amount=100)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = event.orders.get()
    settle_offline(order_payment(order), staff)
    payment, registration = order_payment(order), event.registrations.get()
    open_items.record(staff, space, registration.pk, payment, Decimal("20"))

    # Whoever reads the item first waits a moment for the other one. With a shared lock both arrive.
    both, real, errors, results = threading.Barrier(2), open_items.open_items, [], []

    def read(makerspace_id):
        found = real(makerspace_id)
        try:
            both.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return found

    def settle():
        try:
            open_items.settle(staff, space, registration.pk, payment.pk, Decimal("20"))
            results.append("settled")
        except NotFound:
            results.append("gone")
        except Exception as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)
        finally:
            connection.close()

    monkeypatch.setattr(open_items, "open_items", read)
    threads = [threading.Thread(target=settle) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    monkeypatch.undo()

    assert not errors
    assert sorted(results) == ["gone", "settled"]
    assert AuditLog.objects.filter(action=open_items.SETTLED).count() == 1
    # Too much settled would hide the next money owed.
    open_items.record(staff, space, registration.pk, payment, Decimal("15"))
    assert [Decimal(item["amount"]) for item in open_items.open_items(space.pk)] == [Decimal("15")]


def test_the_member_is_told_once_that_the_money_was_recorded_as_dealt_with():
    from apps.integrations.models import NotificationEnvelope

    buyer = verified("told-buyer")
    space, event, staff, ticket = ticketed_event(amount=100)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = event.orders.get()
    settle_offline(order_payment(order), staff)
    payment, registration = order_payment(order), event.registrations.get()
    open_items.record(staff, space, registration.pk, payment, Decimal("20"))

    open_items.settle(staff, space, registration.pk, payment.pk, Decimal("20"))
    with pytest.raises(NotFound):
        open_items.settle(staff, space, registration.pk, payment.pk, Decimal("20"))

    assert NotificationEnvelope.objects.filter(event="price_drop_settled", recipient=buyer).count() == 1
