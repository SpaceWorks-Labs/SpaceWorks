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
from apps.payments.exceptions_refunds import RefundCaseConflict
from apps.payments.models import Refund, RefundCase
from apps.payments.services_refund_decisions import approve_case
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


def _refund(order, staff, amount, *seats):
    record_offline_refund(order_payment(order), amount=amount, reason="", actor=staff, receipt={
        "method": "cash", "reference": "", "refunded_at": timezone.now()},
        seat_ids=[seat.pk for seat in seats] or None)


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
    _refund(order, staff, "10.00", seat)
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


def test_a_refund_for_the_friend_leaves_the_money_of_the_empty_place(empty_place, django_capture_on_commit_callbacks):
    """r3 F1, input 1: the desk pays the friend back by hand, whose ticket stays; then the empty place is given back."""
    friend = verified("friend")
    _event, staff, order, seat = empty_place(friend)
    other = order.seats.get(buyer_seat=False)
    with django_capture_on_commit_callbacks(execute=True):
        assert _claim(friend, other).status_code == 201
    _refund(order, staff, "10.00", other)
    shown = client_for(staff).get(reverse("admin-event-order-detail", kwargs={"pk": order.pk})).data["place_money"]
    assert [(row["seat_id"], Decimal(row["price"]), Decimal(row["returned"]), Decimal(row["owed"])) for row in shown] == [
        (seat.pk, 10, 0, 10)]
    assert _give_back(staff, order, seat).status_code == 200
    assert RefundCase.objects.get().due_amount == Decimal("10")


def test_the_buyers_place_is_filled_after_the_other_one_was_refunded_and_ended(
        empty_place, django_capture_on_commit_callbacks):
    """r3 F1, input 2: 10 went back for the friend's empty place, which is then given back with nothing owed."""
    _event, staff, order, seat = empty_place(verified("friend"))
    other = order.seats.get(buyer_seat=False)
    _refund(order, staff, "10.00", other)
    assert _give_back(staff, order, other).status_code == 200
    assert not RefundCase.objects.exists()
    order_view = client_for(order.buyer).get(reverse("member-order-detail", kwargs={
        "makerspace_id": order.makerspace_id, "order_id": order.pk})).data
    assert [row["refund_waiting"] for row in order_view["seats"] if row["id"] == other.pk] == [False]
    _sweep(django_capture_on_commit_callbacks, order)
    seat.refresh_from_db()
    assert (seat.status, seat.seating_problem) == ("claimed", "")


def test_a_part_refund_of_two_places_asks_which_one(empty_place):
    _event, staff, order, seat = empty_place(verified("friend"))
    url = reverse("payment-reconciliation-refund-offline", kwargs={
        "makerspace_id": order.makerspace_id, "payment_id": order_payment(order).pk})
    body = {"amount": "10.00", "receipt": {"method": "cash", "refunded_at": timezone.now().isoformat()}}
    asked = client_for(staff).post(url, body, format="json")
    assert (asked.status_code, asked.data["code"]) == (409, "refund_place_required")
    assert [row["seat_id"] for row in asked.data["places"]] == list(order.seats.order_by("pk").values_list("pk", flat=True))
    assert not Refund.objects.exists()
    assert client_for(staff).post(url, {**body, "seat_ids": [seat.pk]}, format="json").status_code == 200
    named = AuditLog.objects.get(action="payment.refund_place_named")
    assert (named.meta["seat_id"], named.meta["refund_id"]) == (seat.pk, Refund.objects.get().pk)
    assert client_for(staff).post(url, {**body, "seat_ids": [seat.pk + 999]}, format="json").status_code == 400


def test_money_that_waits_for_a_place_cannot_also_go_back_directly(empty_place):
    """B25-r9 F3: place 1 is given back and its 10 waits; a direct refund for it is refused, so 10 is paid, not 20."""
    _event, staff, order, seat = empty_place(verified("friend"))
    assert _give_back(staff, order, seat).status_code == 200
    case = RefundCase.objects.get()
    with pytest.raises(RefundCaseConflict) as refused:
        _refund(order, staff, "10.00", seat)
    assert refused.value.detail["code"] == "refund_waiting_for_place"
    approve_case(case, actor=staff, receipt={"method": "cash", "reference": "", "refunded_at": timezone.now()})
    assert [row.amount for row in Refund.objects.all()] == [Decimal("10.00")]


def test_a_place_whose_price_went_back_cannot_be_taken_though_the_fee_was_kept(empty_place):
    """r3 F2, input 1: 10 of 11 went back; the booking fee does not carry a ticket."""
    friend = verified("friend")
    _event, staff, order, _seat = empty_place(friend)
    theirs = order.seats.get(buyer_seat=False)
    _refund(order, staff, "10.00", theirs)
    refused = _claim(friend, theirs)
    assert (refused.status_code, refused.data["code"]) == (409, "place_refunded")
    assert not EventRegistration.objects.exists()


def test_after_a_part_refund_a_person_may_still_take_the_place(empty_place, django_capture_on_commit_callbacks):
    friend = verified("friend")
    _event, staff, order, _seat = empty_place(friend)
    theirs = order.seats.get(buyer_seat=False)
    _refund(order, staff, "4.00", theirs)
    with django_capture_on_commit_callbacks(execute=True):
        assert _claim(friend, theirs).status_code == 201


def test_the_waitlist_skips_a_paid_place_whose_money_went_back(empty_place, django_capture_on_commit_callbacks):
    """r3 F2, input 2: a place sold before 1.0.0 whose registration still waits, then the order is refunded."""
    friend = verified("friend")
    _event, staff, order, seat = empty_place(friend)
    theirs = order.seats.get(buyer_seat=False)
    with django_capture_on_commit_callbacks(execute=True):
        assert _claim(friend, theirs).status_code == 201
    EventRegistration.objects.update(status="waitlisted")
    _refund(order, staff, "20.00")
    assert _give_back(staff, order, seat).status_code == 200  # moves the waitlist up
    assert EventRegistration.objects.get().status == "waitlisted"
