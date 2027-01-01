"""A closed space's expired holds stay due, are still handled, and never hold back an open space (servability L1)."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.events import reminders_payments
from apps.events.models import EventCheckoutHold, EventOrder
from tests.closed_space_helpers import CLOSED, close
from tests.events.collab_helpers import make_member
from tests.parity_0120.e_b5.helpers import world

pytestmark = pytest.mark.django_db


def expired_order(slug, hours, *, hold=True):
    space, event, _staff = world(slug, "events.orders", capacity=5, amount="15")
    order = EventOrder.objects.create(makerspace=space, event=event, buyer=make_member(space, f"{slug}-buyer"),
                                      currency="usd", status="pending")
    if hold:
        EventCheckoutHold.objects.create(makerspace=space, order=order, event=event, seats=1,
                                         expires_at=timezone.now() - timedelta(hours=hours))
    else:
        EventOrder.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(hours=hours))
    return order


@pytest.mark.parametrize("how", CLOSED)
def test_both_spaces_get_their_turn_to_expire(monkeypatch, how):
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids",
                        lambda source, *_rest: set(EventOrder.objects.values_list("makerspace_id", flat=True)))
    closed, waiting = expired_order(f"turn-closed-{how}", 40), expired_order(f"turn-open-{how}", 1)
    close(closed.makerspace, how)
    asked = []
    monkeypatch.setattr(reminders_payments, "_close_expired_rail", lambda order: asked.append(order.pk))

    for _ in range(2):
        reminders_payments.sweep_order_checkouts_task(limit=1)

    waiting.refresh_from_db()
    assert waiting.status == "expired"
    assert closed.pk in asked  # its payment page is still closed


@pytest.mark.parametrize("how", CLOSED)
def test_a_closed_space_is_not_reminded_and_holds_nobody_back(monkeypatch, how):
    monkeypatch.setattr("apps.makerspaces.scheduled_scope.live_space_ids",
                        lambda source, *_rest: set(EventOrder.objects.values_list("makerspace_id", flat=True)))
    closed, waiting = (expired_order(f"remind-{name}-{how}", 48, hold=False) for name in ("closed", "open"))
    close(closed.makerspace, how)

    assert reminders_payments.due_reminders(1) == [waiting.pk]
