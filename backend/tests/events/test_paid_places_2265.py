"""Decision 2265: a paid place is filled, or says why not to the buyer and the desk, and is tried again."""
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.models import EventOrder, EventOrderSeat, EventRegistration
from apps.events.orders_attendees import token_digest
from apps.events.reminders_payments import sweep_order_checkouts_task
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db


def _no_phone(name):
    user = verified(name)
    User.objects.filter(pk=user.pk).update(phone="")
    return User.objects.get(pk=user.pk)


def _bought(capture, buyer, *, quantity=1, **body):
    _space, event, staff, ticket = ticketed_event(amount=10)
    response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": quantity}], **body)
    assert response.status_code == 201, response.data
    return event, staff, EventOrder.objects.get()


def _pay(capture, order, staff):
    with capture(execute=True):
        settle_offline(order_payment(order), staff)


def _sweep(capture):
    with capture(execute=True):
        sweep_order_checkouts_task()


def _legacy(order):
    """The place as an update from before 1.0.0 finds it: paid, empty and never examined."""
    order.seats.update(buyer_seat=False, seating_problem="", seating_checked_at=None)


def test_a_buyer_and_a_guest_without_a_phone_number_both_get_their_place(django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    buyer, friend = _no_phone("buyer"), _no_phone("friend")
    event, staff, order = _bought(capture, buyer, quantity=2, attendees=[friend.email])
    _pay(capture, order, staff)
    assert EventRegistration.objects.get(event=event).member == buyer
    EventOrderSeat.objects.filter(order=order, status="unclaimed").update(claim_token_digest=token_digest("t"))
    with capture(execute=True):
        claimed = client_for(friend).post(reverse("member-ticket-claim", kwargs={"token": "t"}), {}, format="json")
    assert claimed.status_code == 201, claimed.data
    assert set(order.seats.values_list("status", flat=True)) == {"claimed"}


def test_people_who_paid_before_the_update_are_seated_once(django_capture_on_commit_callbacks, monkeypatch):
    capture = django_capture_on_commit_callbacks
    buyer = _no_phone("buyer")
    event, staff, order = _bought(capture, buyer)
    with monkeypatch.context() as patch:
        patch.setattr("apps.events.orders_claims.fill_seat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
        _pay(capture, order, staff)
    _legacy(order)
    _sweep(capture)
    _sweep(capture)
    assert EventRegistration.objects.get(event=event).member == buyer
    assert order.seats.get().status == "claimed"


def test_an_empty_paid_place_is_shown_to_buyer_and_desk_and_tried_again(django_capture_on_commit_callbacks, monkeypatch):
    capture = django_capture_on_commit_callbacks
    buyer = verified("buyer")
    event, staff, order = _bought(capture, buyer)
    with monkeypatch.context() as patch:
        patch.setattr("apps.events.orders_claims.fill_seat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
        _pay(capture, order, staff)
    mine = client_for(buyer).get(reverse("member-order-detail", kwargs={
        "makerspace_id": event.makerspace_id, "order_id": order.pk}))
    desk = client_for(staff).get(f"/api/v1/admin/event-orders/{order.pk}/")
    assert mine.data["seats"][0]["seating_problem"] == desk.data["seats"][0]["seating_problem"] == "try_again"
    assert AuditLog.objects.filter(action="event.seat_not_filled").count() == 1
    _sweep(capture)  # not yet due
    assert order.seats.get().status == "unclaimed"
    order.seats.update(seating_checked_at=timezone.now() - timedelta(hours=1))
    _sweep(capture)
    seat = order.seats.get()
    assert (seat.status, seat.seating_problem) == ("claimed", "")


@pytest.mark.parametrize("change", [
    {"registration_requires_approval": True}, {"registration_audience": "invite"}, {"is_public": False}, {"capacity": 1},
])
def test_a_later_change_by_the_organiser_never_empties_a_sold_place(change, django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    first, second = verified("first"), verified("second")
    event, staff, order = _bought(capture, first, quantity=2, attendees=[second.email])
    _pay(capture, order, staff)
    for key, value in change.items():
        setattr(event, key, value)
    event.save(update_fields=list(change))
    EventOrderSeat.objects.filter(order=order, status="unclaimed").update(claim_token_digest=token_digest("t"))
    with capture(execute=True):
        claimed = client_for(second).post(reverse("member-ticket-claim", kwargs={"token": "t"}), {}, format="json")
    assert (claimed.status_code, claimed.data.get("status")) == (201, "registered"), claimed.data


def test_a_buyer_who_changed_their_address_after_ordering_still_gets_their_place(django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    buyer = verified("buyer")
    _event, staff, order = _bought(capture, buyer)
    User.objects.filter(pk=buyer.pk).update(email="new@example.test")
    _pay(capture, order, staff)
    seat = order.seats.get()
    assert (seat.status, seat.attendee_email) == ("claimed", "new@example.test")


def test_an_address_already_on_the_list_is_refused_before_any_money(django_capture_on_commit_callbacks):
    buyer = verified("buyer")
    _space, event, _staff, ticket = ticketed_event(amount=10)
    EventRegistration.objects.create(event=event, name="Guest", email=buyer.email)
    refused = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    assert (refused.status_code, refused.data["code"]) == (409, "already_registered")
    assert not EventOrder.objects.exists()


def test_an_account_without_an_email_is_told_before_any_money():
    buyer = verified("buyer")
    _space, event, _staff, ticket = ticketed_event(amount=10)
    User.objects.filter(pk=buyer.pk).update(email="")
    refused = place(User.objects.get(pk=buyer.pk), event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
    assert (refused.status_code, refused.data["code"]) == (400, "email_required")
    assert not EventOrder.objects.exists()


def test_a_guest_who_may_not_take_the_place_leaves_the_reason_for_the_buyer(django_capture_on_commit_callbacks):
    capture = django_capture_on_commit_callbacks
    buyer, friend = verified("buyer"), verified("friend")
    event, staff, order = _bought(capture, buyer, quantity=2, attendees=[friend.email])
    _pay(capture, order, staff)
    EventRegistration.objects.create(event=event, name="Guest", email=friend.email)
    seat = order.seats.get(status="unclaimed")
    EventOrderSeat.objects.filter(pk=seat.pk).update(claim_token_digest=token_digest("t"))
    url = reverse("member-ticket-claim", kwargs={"token": "t"})
    assert client_for(friend).post(url, {}, format="json").status_code == 400
    seat.refresh_from_db()
    assert (seat.status, seat.seating_problem) == ("unclaimed", "contact_taken")
