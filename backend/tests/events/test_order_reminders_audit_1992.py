from unittest.mock import patch

import pytest

from apps.encryption.events_admission import strict_scope
from apps.events.models import EventOrder
from apps.events.reminders_payments import expire, remind
from tests.events.orders_helpers import place, ticketed_event, verified
from tests.events.test_notice_workers_admission_evn import _due_order

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("events_rail")]


def test_order_expiry_keeps_a_live_hold_and_pending_payment():
    from tests.events.orders_helpers import order_payment

    _, event, _, ticket = ticketed_event()
    response = place(verified("still-paying"), event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    assert response.status_code == 201
    order = EventOrder.objects.get(event=event)

    expire(order.pk)

    order.refresh_from_db()
    assert order.status == EventOrder.Status.PENDING
    assert order.hold.released_at is None
    assert order_payment(order).status == "pending"


def test_order_reminder_can_retry_if_its_notice_write_fails(monkeypatch):
    _, order, _ = _due_order("audit-reminder-retry", monkeypatch)
    with patch("apps.events.notices_r2_l6.order_notice", side_effect=RuntimeError("write failed")):
        with strict_scope(fresh=True), pytest.raises(RuntimeError, match="write failed"):
            remind(order.pk)

    order.refresh_from_db()
    assert order.reminded_at is None

    with strict_scope(fresh=True):
        assert remind(order.pk) is True
        assert remind(order.pk) is False
