"""B02 F2 and F10: a paid ticket order ends refunded or due for refund, whatever order things happen in."""
import logging

import pytest
from django.db import transaction

from apps.events import orders_refunds, services_write_boundary
from apps.events.models import Event, EventOrder, EventOrderDue
from apps.events.orders_settlement import settle_paid_order
from apps.payments.models import Payment, RefundCase
from apps.payments.online_settlement import flag_terminal_capture
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db


def _pending_order():
    _space, event, staff, ticket = ticketed_event(amount=10)
    buyer = verified("buyer")
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    return event, staff, EventOrder.objects.get()


def _cancel(event, actor):
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED)
    event.refresh_from_db()
    for order_id in EventOrder.objects.filter(event=event).values_list("pk", flat=True):
        orders_refunds.refund_step(event, actor, order_id=order_id)
    orders_refunds.refund_step(event, actor)


def test_paid_but_unseated_then_cancelled_is_due_once():
    event, staff, order = _pending_order()
    settle_offline(order_payment(order), staff)  # no on-commit callbacks: the order is never seated
    _cancel(event, staff)
    _cancel(event, staff)
    due = EventOrderDue.objects.get()
    assert due.kind == EventOrderDue.Kind.EVENT_CANCELLED and due.amount == 10


def test_cancelled_then_paid_opens_one_case_even_when_the_webhook_is_replayed():
    event, staff, order = _pending_order()
    payment = order_payment(order)
    _cancel(event, staff)
    for _delivery in range(2):
        with transaction.atomic():
            locked = Payment.objects.select_for_update().get(pk=payment.pk)
            flag_terminal_capture(locked, provider=Payment.Provider.STRIPE, capture_id="pi_b02", event_id="evt_b02",
                                  minor=1000, currency=locked.currency)
    assert RefundCase.objects.filter(payment=payment, kind=RefundCase.Kind.DUE).count() == 1


def test_settlement_that_arrives_after_the_event_closed_owes_the_money_back():
    event, staff, order = _pending_order()
    settle_offline(order_payment(order), staff)
    Event.objects.filter(pk=event.pk).update(status=Event.Status.CANCELLED)  # the refund hook never ran
    settle_paid_order(order.pk)
    order.refresh_from_db()
    assert order.status == EventOrder.Status.UNFULFILLED
    assert EventOrderDue.objects.get().amount == 10


def test_a_failed_refund_hook_logs_its_cause(monkeypatch, caplog, django_capture_on_commit_callbacks):
    _space, event, staff, _ticket = ticketed_event(amount=0)

    def broken(function, **_more):
        def run(*args, **kwargs):
            raise RuntimeError("boom")
        return run

    monkeypatch.setattr(services_write_boundary, "event_write", broken)
    with caplog.at_level(logging.ERROR), django_capture_on_commit_callbacks(execute=True):
        orders_refunds.after_event_charges(event, staff)
    record = next(row for row in caplog.records if row.message == "event_order_refund_hook_failed")
    assert record.exc_info
