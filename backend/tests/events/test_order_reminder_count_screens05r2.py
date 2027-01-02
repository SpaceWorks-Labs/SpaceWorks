"""screens-05-r2 F7: a buyer who reminds people learns how many reminders really went out."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events import orders_attendees, views_ticketing_orders as views
from apps.events.models import EventOrder
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import place, ticketed_event, verified

pytestmark = pytest.mark.area_events


@pytest.mark.parametrize("sent", [0, 2])
def test_the_answer_carries_the_count(monkeypatch, sent):
    order = SimpleNamespace(refresh_from_db=lambda: None)
    monkeypatch.setattr(orders_attendees, "chase", lambda order, *, member: sent)
    monkeypatch.setattr(views, "project_order", lambda order, *, request: {"id": 4})
    view = views.MemberOrderChaseView()
    monkeypatch.setattr(view, "order", lambda *args: order)
    assert view.post(SimpleNamespace(user=None), 1, 4).data == {"id": 4, "reminders_sent": sent}


@pytest.mark.django_db
def test_a_person_reminded_today_is_not_counted_again(django_capture_on_commit_callbacks):
    space, event, _staff, ticket = ticketed_event(amount=0)
    buyer = verified("buyer")
    with django_capture_on_commit_callbacks(execute=True):
        place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 2}], attendees=["friend@example.test"])
    order = EventOrder.objects.get()
    order.seats.filter(attendee_email="friend@example.test").update(invited_at=timezone.now() - timedelta(days=2), reminded_at=None)
    url = reverse("member-order-chase", kwargs={"makerspace_id": space.pk, "order_id": order.pk})
    assert [client_for(buyer).post(url).data["reminders_sent"] for _ in range(2)] == [1, 0]
