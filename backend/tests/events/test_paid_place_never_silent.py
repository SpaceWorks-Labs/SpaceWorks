"""Decision 2265, round 2: a paid place the ordinary retry does not reach is settled or says why, once."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.events.models import Event, EventOrder, EventRegistration
from apps.events.reminders_payments import sweep_order_checkouts_task
from tests.events.orders_helpers import order_payment, place, settle_offline, ticketed_event, verified

pytestmark = pytest.mark.django_db


@pytest.fixture
def world(django_capture_on_commit_callbacks, monkeypatch):
    buyer = verified("buyer")
    User.objects.filter(pk=buyer.pk).update(phone="")
    _space, event, staff, ticket = ticketed_event(amount=10)
    assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
    order = EventOrder.objects.get()

    def pay(*, works):
        with monkeypatch.context() as patch, django_capture_on_commit_callbacks(execute=True):
            if not works:
                patch.setattr("apps.events.orders_claims.fill_seat",
                              lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
            settle_offline(order_payment(order), staff)
        return buyer, event, order

    return pay


def _sweep(capture, order):
    order.seats.filter(seating_checked_at__isnull=False).update(seating_checked_at=timezone.now() - timedelta(hours=1))
    with capture(execute=True):
        sweep_order_checkouts_task()


def _reasons():
    return list(AuditLog.objects.filter(action="event.seat_not_filled").order_by("pk").values_list("meta__reason", flat=True))


@pytest.mark.parametrize("never_examined", [True, False])
@pytest.mark.parametrize("over", [{"status": "completed"}, {"ends_at": timezone.now() - timedelta(minutes=1),
                                                          "starts_at": timezone.now() - timedelta(hours=2)}])
def test_a_place_of_an_event_that_is_over_says_so_and_registers_nobody(
        never_examined, over, world, django_capture_on_commit_callbacks):
    _buyer, event, order = world(works=False)
    if never_examined:
        order.seats.update(buyer_seat=False, seating_problem="", seating_checked_at=None)
    Event.objects.filter(pk=event.pk).update(**over)
    _sweep(django_capture_on_commit_callbacks, order)
    written = _reasons()
    _sweep(django_capture_on_commit_callbacks, order)
    seat = order.seats.get()
    assert (seat.status, seat.seating_problem) == ("unclaimed", "closed")
    assert _reasons() == written == ["try_again", "closed"]
    assert not EventRegistration.objects.exists()


@pytest.mark.parametrize("waiting", ["waitlisted", "pending_approval"])
def test_a_paid_registration_that_was_left_waiting_is_confirmed(waiting, world, django_capture_on_commit_callbacks):
    _buyer, event, order = world(works=True)
    EventRegistration.objects.filter(event=event).update(status=waiting)
    order.seats.update(seating_checked_at=None)
    Event.objects.filter(pk=event.pk).update(registration_requires_approval=True, capacity=1)
    _sweep(django_capture_on_commit_callbacks, order)
    _sweep(django_capture_on_commit_callbacks, order)
    assert EventRegistration.objects.get(event=event).status == "registered"
    assert AuditLog.objects.filter(action="event.registration_promoted", meta__promotion_mode="paid_place").count() == 1
    assert order.seats.get().seating_problem == ""


def test_a_waiting_registration_that_cannot_be_confirmed_keeps_a_reason(
        world, django_capture_on_commit_callbacks, monkeypatch):
    _buyer, event, order = world(works=True)
    EventRegistration.objects.filter(event=event).update(status="waitlisted")
    monkeypatch.setattr("apps.events.services_registration_state._promote",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    _sweep(django_capture_on_commit_callbacks, order)
    _sweep(django_capture_on_commit_callbacks, order)
    assert EventRegistration.objects.get(event=event).status == "waitlisted"
    assert order.seats.get().seating_problem == "try_again"
    assert _reasons() == ["try_again"]


def test_a_switched_off_buyer_account_leaves_a_reason(world, django_capture_on_commit_callbacks):
    buyer, _event, order = world(works=False)
    order.seats.update(buyer_seat=False, seating_problem="", seating_checked_at=None)
    User.objects.filter(pk=buyer.pk).update(is_active=False)
    _sweep(django_capture_on_commit_callbacks, order)
    _sweep(django_capture_on_commit_callbacks, order)
    seat = order.seats.get()
    assert (seat.status, seat.seating_problem, seat.buyer_seat) == ("unclaimed", "not_allowed", True)
    assert _reasons() == ["try_again", "not_allowed"]
    assert not EventRegistration.objects.exists()
