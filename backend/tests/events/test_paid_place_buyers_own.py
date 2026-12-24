"""Decision 2265, round 2: every place that is the buyer's own is really tried again."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.events.models import EventOrder, EventRegistration
from apps.events.orders_attendees import assign_attendees
from apps.events.reminders_payments import sweep_order_checkouts_task
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db


@pytest.fixture
def paid(django_capture_on_commit_callbacks, monkeypatch):
    """Buys, lets `before_paying(order)` run, and pays while the first try fails for a passing reason."""
    def build(buyer, before_paying=lambda order: None, **body):
        _space, event, staff, ticket = ticketed_event(amount=10)
        response = place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": body.pop("quantity", 1)}], **body)
        assert response.status_code == 201, response.data
        order = EventOrder.objects.get()
        before_paying(order)
        with monkeypatch.context() as patch, django_capture_on_commit_callbacks(execute=True):
            patch.setattr("apps.events.orders_claims.fill_seat", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
            settle_offline(order_payment(order), staff)
        return event, order
    return build


def _sweep_later(capture, order):
    order.seats.filter(seating_checked_at__isnull=False).update(seating_checked_at=timezone.now() - timedelta(hours=1))
    with capture(execute=True):
        sweep_order_checkouts_task()


def _unmarked(order):
    """An order placed before the update: no place is marked as the buyer's."""
    order.seats.update(buyer_seat=False)


def test_an_order_from_before_the_update_that_is_paid_after_it(paid, django_capture_on_commit_callbacks):
    buyer = verified("buyer")
    event, order = paid(buyer, _unmarked)
    assert order.seats.get().seating_problem == "try_again"
    _sweep_later(django_capture_on_commit_callbacks, order)
    assert order.seats.get().status == "claimed"
    assert EventRegistration.objects.get(event=event).member == buyer


def test_a_buyer_for_others_only_who_then_names_themselves(paid, django_capture_on_commit_callbacks):
    buyer = verified("buyer")
    _event, order = paid(buyer, lambda order: assign_attendees(
        order, member=buyer, assignments={order.seats.get().pk: buyer.email}), buyer_attends=False)
    _sweep_later(django_capture_on_commit_callbacks, order)
    assert order.seats.get().status == "claimed"


@pytest.mark.parametrize("old_address", ["was@example.test", ""])
def test_an_old_paid_place_whose_buyer_has_another_address_now(old_address, paid, django_capture_on_commit_callbacks):
    buyer = verified("buyer")
    event, order = paid(buyer)
    order.seats.update(buyer_seat=False, seating_problem="", seating_checked_at=None, attendee_email=old_address)
    _sweep_later(django_capture_on_commit_callbacks, order)
    assert order.seats.get().status == "claimed"
    assert EventRegistration.objects.get(event=event).member == buyer


def test_an_old_place_of_a_named_friend_is_left_to_them(paid, django_capture_on_commit_callbacks):
    buyer = verified("buyer")
    friend = verified("friend")
    User.objects.filter(pk=friend.pk).update(phone="")
    event, order = paid(buyer, quantity=2, attendees=[friend.email])
    mine, theirs = order.seats.order_by("pk")
    order.seats.update(buyer_seat=False, seating_problem="", seating_checked_at=None)
    _sweep_later(django_capture_on_commit_callbacks, order)
    mine.refresh_from_db()
    theirs.refresh_from_db()
    assert (mine.status, theirs.status, theirs.seating_problem) == ("claimed", "unclaimed", "")
    assert EventRegistration.objects.get(event=event).member == buyer


def test_an_old_first_place_the_buyer_gave_to_a_friend_is_theirs(paid, django_capture_on_commit_callbacks):
    buyer, friend = verified("buyer"), verified("friend")
    _event, order = paid(buyer, lambda order: assign_attendees(
        order, member=buyer, assignments={order.seats.get().pk: friend.email}))
    order.seats.update(buyer_seat=False, seating_problem="", seating_checked_at=None)
    _sweep_later(django_capture_on_commit_callbacks, order)
    assert order.seats.get().status == "unclaimed"
    assert not EventRegistration.objects.exists()
