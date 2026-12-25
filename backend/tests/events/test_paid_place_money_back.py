"""Decision 2265, round 2: money given back ends a place, and staff can give back just the empty one."""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.events.models import EventOrder, EventOrderDue, EventOrderSeat, EventRegistration
from apps.events.orders_attendees import token_digest
from apps.events.reminders_payments import sweep_order_checkouts_task
from apps.payments.models import Payment, Refund, RefundCase
from apps.payments.services_refunds_offline import record_offline_refund
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, make_staff, order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db


@pytest.fixture
def empty_place(django_capture_on_commit_callbacks, monkeypatch):
    """A paid order whose buyer's own place failed; further places wait for named friends."""
    def build(*friends):
        buyer = verified("buyer")
        _space, event, staff, ticket = ticketed_event(amount=10)
        assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1 + len(friends)}],
                     attendees=[friend.email for friend in friends]).status_code == 201
        order = EventOrder.objects.get()
        with monkeypatch.context() as patch, django_capture_on_commit_callbacks(execute=True):
            patch.setattr("apps.events.orders_claims.fill_seat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
            settle_offline(order_payment(order), staff)
        return event, staff, order, order.seats.get(buyer_seat=True)
    return build


def _refund(order, staff, amount):
    record_offline_refund(order_payment(order), amount=amount, reason="", actor=staff, receipt={
        "method": "cash", "reference": "", "refunded_at": timezone.now()})


def _sweep(capture, order):
    order.seats.update(seating_checked_at=timezone.now() - timedelta(hours=1))
    with capture(execute=True):
        sweep_order_checkouts_task()


def _give_back(who, order, seat):
    return client_for(who).post(reverse("admin-event-order-seat-give-back", kwargs={
        "pk": order.pk, "seat_id": seat.pk}), {}, format="json")


def _claim(who, seat):
    EventOrderSeat.objects.filter(pk=seat.pk).update(claim_token_digest=token_digest("t"))
    return client_for(who).post(reverse("member-ticket-claim", kwargs={"token": "t"}), {}, format="json")


@pytest.mark.parametrize("amount", ["10.00", "4.00"])
def test_the_sweep_never_fills_a_place_whose_money_went_back(amount, empty_place, django_capture_on_commit_callbacks):
    _event, staff, order, seat = empty_place()
    _refund(order, staff, amount)
    _sweep(django_capture_on_commit_callbacks, order)
    _sweep(django_capture_on_commit_callbacks, order)
    seat.refresh_from_db()
    assert (seat.status, seat.seating_problem) == ("unclaimed", "refunded")
    assert not EventRegistration.objects.exists()
    assert AuditLog.objects.filter(action="event.seat_not_filled", meta__reason="refunded").count() == 1


def test_a_claim_link_of_a_refunded_order_is_refused(empty_place):
    friend = verified("friend")
    _event, staff, order, _seat = empty_place(friend)
    _refund(order, staff, "20.00")
    refused = _claim(friend, order.seats.get(buyer_seat=False))
    assert (refused.status_code, refused.data["code"]) == (409, "place_refunded")
    assert not EventRegistration.objects.exists()


def test_a_refund_that_fails_lets_the_next_sweep_fill_the_place(empty_place, django_capture_on_commit_callbacks):
    _event, staff, order, seat = empty_place()
    Payment.objects.filter(pk=order_payment(order).pk).update(status="paid_online", provider="stripe")
    refund = Refund.objects.create(payment=order_payment(order), amount=Decimal("10"), currency=order.currency,
                                   provider="stripe", created_by=staff)
    _sweep(django_capture_on_commit_callbacks, order)
    seat.refresh_from_db()
    assert (seat.status, seat.seating_problem) == ("unclaimed", "refunded")  # a pending refund counts
    Refund.objects.filter(pk=refund.pk).update(status=Refund.Status.FAILED)
    _sweep(django_capture_on_commit_callbacks, order)
    seat.refresh_from_db()
    assert (seat.status, seat.seating_problem) == ("claimed", "")


def test_staff_give_back_only_the_empty_place(empty_place, django_capture_on_commit_callbacks):
    friend = verified("friend")
    _event, staff, order, seat = empty_place(friend)
    other = order.seats.get(buyer_seat=False)
    with django_capture_on_commit_callbacks(execute=True):
        assert _claim(friend, other).status_code == 201
    given = _give_back(staff, order, seat)
    assert given.status_code == 200, given.data
    assert {row["id"]: row["status"] for row in given.data["seats"]} == {seat.pk: "void", other.pk: "claimed"}
    case = RefundCase.objects.get()
    assert (case.due_amount, case.status) == (Decimal("10"), "open")
    assert EventOrderDue.objects.get().seat_id == seat.pk
    assert EventRegistration.objects.get().status == "registered"
    assert AuditLog.objects.get(action="event.order_seat_given_back").actor == staff
    again = _give_back(staff, order, seat)
    assert (again.status_code, again.data["code"]) == (409, "place_not_empty")
    taken = _give_back(staff, order, other)
    assert (taken.status_code, taken.data["code"]) == (409, "place_not_empty")
    assert RefundCase.objects.get().due_amount == Decimal("10")


def test_a_refund_already_made_by_hand_is_not_owed_out_of_the_other_ticket(empty_place):
    friend = verified("friend")
    _event, staff, order, seat = empty_place(friend)
    _refund(order, staff, "10.00")
    assert _give_back(staff, order, seat).status_code == 200
    assert not RefundCase.objects.exists()


def test_only_the_event_team_may_give_a_place_back(empty_place):
    _event, _staff, order, seat = empty_place()
    assert _give_back(seat.order.buyer, order, seat).status_code == 404
    assert _give_back(verified("stranger"), order, seat).status_code == 404
    seat.refresh_from_db()
    assert seat.status == "unclaimed"


def test_event_staff_of_another_space_get_the_answer_for_a_missing_order(empty_place):
    _event, _staff, order, seat = empty_place()
    foreign = make_staff(l6_space("foreign-orders"))
    missing = client_for(foreign).post(reverse("admin-event-order-seat-give-back", kwargs={
        "pk": order.pk + 999, "seat_id": seat.pk}), {}, format="json")
    refused = _give_back(foreign, order, seat)
    assert (refused.status_code, refused.data) == (missing.status_code, missing.data)
    assert refused.status_code == 404
    seat.refresh_from_db()
    assert seat.status == "unclaimed"


def test_a_place_of_an_event_that_is_over_can_still_be_given_back(empty_place):
    event, staff, order, seat = empty_place()
    type(event).objects.filter(pk=event.pk).update(
        status="completed", starts_at=timezone.now() - timedelta(days=2), ends_at=timezone.now() - timedelta(days=1))
    assert _give_back(staff, order, seat).status_code == 200
    assert RefundCase.objects.get().due_amount == Decimal("10")


def test_a_place_given_back_while_somebody_claims_it_ends_in_one_of_the_two(empty_place):
    """Both take the event and the seat lock, so the second always reads what the first wrote."""
    friend = verified("friend")
    _event, staff, order, _seat = empty_place(friend)
    theirs = order.seats.get(buyer_seat=False)
    assert _give_back(staff, order, theirs).status_code == 200
    assert _claim(friend, theirs).status_code == 404
    assert not EventRegistration.objects.exists()
