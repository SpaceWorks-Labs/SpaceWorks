import pytest

from apps.audit.models import AuditLog
from apps.events.models import EventCheckoutHold, EventCommandReceipt, EventOrder, EventOrderSeat
from apps.events.promos import create_promo
from apps.payments.models import MakerspacePaymentSettings, Payment
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import order_url, quote, ticketed_event, verified

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("events_rail")]
KEY = "52cd196b-b550-40c1-a1da-ceb405390838"


def _place(event, buyer, ticket, *, key=KEY, quantity=1, **body):
    return client_for(buyer).post(
        order_url(event), {"tickets": [{"ticket_type_id": ticket.pk, "quantity": quantity}], **body},
        format="json", HTTP_IDEMPOTENCY_KEY=key,
    )


def test_same_order_replays_even_with_the_last_seat_and_promo_use_taken():
    space, event, staff, ticket = ticketed_event(capacity=1, ticket_capacity=1)
    buyer = verified("fp-b-ticket-buyer")
    promo, code = create_promo(event, actor=staff, percent_off=10, max_uses=1)
    first = _place(event, buyer, ticket, promo_code=code)
    assert first.status_code == 201, first.data

    retry = _place(event, buyer, ticket, promo_code=code)
    assert retry.status_code == 201, retry.data
    order_id = first.data["order"]["id"]
    assert retry.data["order"]["id"] == order_id
    promo.refresh_from_db()
    assert promo.uses == 1
    assert EventOrder.objects.filter(event=event).count() == 1
    assert EventOrderSeat.objects.filter(order_id=order_id).count() == 1
    assert EventCheckoutHold.objects.get(event=event, order_id=order_id).seats == 1
    assert Payment.objects.filter(makerspace=space, subject_type="event_order", subject_id=order_id).count() == 1
    assert AuditLog.objects.filter(makerspace=space, action="event.order_created").count() == 1
    receipt = EventCommandReceipt.objects.get(event=event, actor=buyer, operation_uuid=KEY)
    assert receipt.response_reference == {"order_id": order_id}


def test_changed_body_conflicts_and_a_different_actor_gets_their_own_order():
    _, event, _, ticket = ticketed_event()
    buyer, other = verified("fp-b-ticket-first"), verified("fp-b-ticket-other")
    first = _place(event, buyer, ticket)
    assert first.status_code == 201, first.data
    conflict = _place(event, buyer, ticket, quantity=2)
    assert conflict.status_code == 409, conflict.data
    assert conflict.data["code"] == "idempotency_conflict"
    second = _place(event, other, ticket)
    assert second.status_code == 201, second.data
    assert second.data["order"]["id"] != first.data["order"]["id"]
    assert EventOrder.objects.filter(event=event).count() == 2


def test_malformed_key_is_a_typed_refusal_with_no_order():
    _, event, _, ticket = ticketed_event()
    response = _place(event, verified("fp-b-ticket-invalid"), ticket, key="invalid")
    assert response.status_code == 400, response.data
    assert response.data["code"] == "invalid_idempotency_key"
    assert not EventOrder.objects.filter(event=event).exists()


def test_pay_what_you_want_refuses_excess_precision_before_rounding():
    space, event, _, ticket = ticketed_event(pricing_mode="pwyw", min_amount=1)
    MakerspacePaymentSettings.objects.update_or_create(makerspace=space, defaults={"default_currency": "jpy"})
    response = quote(verified("fp-b-pwyw"), event, [{"ticket_type_id": ticket.pk, "quantity": 1, "amount": "100.50"}])
    assert response.status_code == 400, response.data
    assert response.data["code"] == "invalid_amount_precision"
