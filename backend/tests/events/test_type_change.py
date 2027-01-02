"""L6 G32: ticket-type change pays the difference or opens a staff-approved refund case."""

from decimal import Decimal

import pytest
from django.urls import reverse

from apps.audit.models import AuditLog
from apps.events.models import EventOrder, EventRegistration
from apps.events.orders_pricing import paid_ticket_price
from apps.events.ticketing import create_ticket
from apps.payments.models import Payment, RefundCase
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import order_payment, place, settings_for, settle_offline, ticketed_event, verified
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = pytest.mark.django_db


def _change(user, registration, ticket):
    return client_for(user).post(reverse("member-ticket-change-type", kwargs={
        "makerspace_id": registration.event.makerspace_id, "pk": registration.pk}),
        {"ticket_type_id": ticket.pk}, format="json")


def _bought(django_capture_on_commit_callbacks, amount=10, capacity=0):
    space, event, staff, ticket = ticketed_event(amount=amount, capacity=capacity)
    settings_for(event, type_changes_allowed=True)
    buyer = verified("buyer")
    place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(order_payment(EventOrder.objects.get()), staff)
    return event, staff, buyer, buyer.event_registrations.get()


def test_cheaper_type_switches_now_and_opens_refund_case(django_capture_on_commit_callbacks):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks)
    cheaper = create_ticket(event, actor=staff, name="Student", amount=Decimal(4))
    old_id = registration.ticket_type_id
    assert paid_ticket_price(registration)[0] == Decimal("10.00")
    response = _change(buyer, registration, cheaper)
    assert response.status_code == 200 and response.data["status"] == "changed"
    registration.refresh_from_db()
    assert registration.ticket_type == cheaper
    case = RefundCase.objects.get()
    assert case.due_amount == Decimal("6.00") and case.status == "open"
    meta = AuditLog.objects.get(action="event.ticket_type_changed", target_id=str(registration.pk)).meta
    assert meta == {"registration_id": registration.pk, "from_ticket_type_id": old_id, "ticket_type_id": cheaper.pk,
                    "order_id": None, "before": old_id, "after": cheaper.pk, "amount": "-6.00",
                    "difference": "-6.00", "currency": case.payment.currency, "proposed": False}
    assert paid_ticket_price(registration)[0] == Decimal("4.00")


@pytest.mark.parametrize("full_at_quote", [False, True])
def test_dearer_type_needs_a_paid_difference(django_capture_on_commit_callbacks, full_at_quote):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks, capacity=1 if full_at_quote else 2)
    old_id = registration.ticket_type_id
    vip = create_ticket(event, actor=staff, name="VIP", amount=Decimal(25), capacity=1)
    response = _change(buyer, registration, vip)
    assert response.status_code == 200 and response.data["status"] == "payment_required"
    change = EventOrder.objects.get(kind="type_change")
    payment = Payment.objects.get(subject_type="event_order", subject_id=change.pk)
    assert payment.amount == Decimal("15.00")
    proposed = AuditLog.objects.get(action="event.order_created", target_id=str(change.pk)).meta
    assert proposed == {"order_id": change.pk, "kind": "type_change", "registration_id": registration.pk,
                        "before": old_id, "after": vip.pk, "amount": "15.00", "difference": "15.00",
                        "currency": payment.currency, "proposed": True, "total": "15.00"}
    if not full_at_quote:
        EventRegistration.objects.create(event=event, ticket_type_id=old_id, member=verified("last-seat"),
                                         status=EventRegistration.Status.REGISTERED)
    registration.refresh_from_db()
    assert registration.ticket_type != vip
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(payment, staff)
    registration.refresh_from_db()
    assert registration.ticket_type == vip
    assert paid_ticket_price(registration)[0] == Decimal("25.00")
    change.refresh_from_db()
    assert change.status == EventOrder.Status.PAID
    assert not RefundCase.objects.exists()
    meta = AuditLog.objects.get(action="event.ticket_type_changed", target_id=str(registration.pk)).meta
    assert meta == {"registration_id": registration.pk, "from_ticket_type_id": old_id, "ticket_type_id": vip.pk,
                    "order_id": change.pk, "before": old_id, "after": vip.pk, "amount": "15.00",
                    "difference": "15.00", "currency": payment.currency, "proposed": False}


def test_type_change_refuses_when_the_target_type_is_full(django_capture_on_commit_callbacks):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks, capacity=2)
    vip = create_ticket(event, actor=staff, name="VIP", amount=Decimal(25), capacity=1)
    EventRegistration.objects.create(event=event, ticket_type=vip, member=verified("last-vip"),
                                     status=EventRegistration.Status.REGISTERED)
    assert response_pair(_change(buyer, registration, vip)) == (409, "sold_out")
    assert not EventOrder.objects.filter(kind="type_change").exists()
    assert not RefundCase.objects.exists()


def test_paid_type_change_keeps_the_old_type_if_the_target_fills(django_capture_on_commit_callbacks):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks, capacity=2)
    old_id = registration.ticket_type_id
    vip = create_ticket(event, actor=staff, name="VIP", amount=Decimal(25), capacity=1)
    response = _change(buyer, registration, vip)
    assert response_pair(response) == (200, None)
    assert response.data["status"] == "payment_required"
    change = EventOrder.objects.get(kind="type_change")
    payment = order_payment(change)
    EventRegistration.objects.create(event=event, ticket_type=vip, member=verified("late-vip"),
                                     status=EventRegistration.Status.REGISTERED)
    with django_capture_on_commit_callbacks(execute=True):
        settle_offline(payment, staff)
    change.refresh_from_db()
    registration.refresh_from_db()
    assert (change.status, registration.ticket_type_id) == (EventOrder.Status.UNFULFILLED, old_id)
    case = RefundCase.objects.get(payment=payment)
    assert (case.status, case.due_amount) == ("open", Decimal("15.00"))
    assert not AuditLog.objects.filter(action="event.ticket_type_changed", target_id=str(registration.pk)).exists()


def test_crew_place_cannot_become_a_paid_ticket():
    _, event, staff, vip = ticketed_event(amount=25, capacity=1)
    settings_for(event, type_changes_allowed=True)
    buyer = verified("crew-holder")
    registration = EventRegistration.objects.create(event=event, member=buyer, is_crew=True,
                                                     status=EventRegistration.Status.REGISTERED)
    assert response_pair(_change(buyer, registration, vip)) == (409, "type_change_not_allowed")
    assert not EventOrder.objects.filter(kind="type_change").exists()
    assert not RefundCase.objects.exists()


def test_type_change_refused_when_not_allowed(django_capture_on_commit_callbacks):
    event, staff, buyer, registration = _bought(django_capture_on_commit_callbacks)
    settings_for(event, type_changes_allowed=False)
    other = create_ticket(event, actor=staff, name="Other", amount=Decimal(10))
    assert response_pair(_change(buyer, registration, other)) == (409, "transfer_not_allowed")
