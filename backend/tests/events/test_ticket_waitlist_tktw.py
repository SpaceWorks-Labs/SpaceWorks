"""Lane TICKET-WAITLIST (1.0.0): raising a ticket type's capacity, or re-activating it, promotes its waitlist.

Same gate and count as `update_event` (decisions 1162, 1165); FIFO by waitlist position. The stubbed twins
patch the promotion itself to show the waitlist stays stranded without it (decision 1135: no product reverts).
"""
import pytest
from django.urls import reverse

from apps.events.models import EventRegistration
from apps.events.ticketing_edit import update_ticket
from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import l6_space, ticketed_event, verified

pytestmark = pytest.mark.django_db


def _queue(slug, *, ticket_capacity=1, active=True):
    space = l6_space(slug, features=["events.orders", "events.seat_holds", "events.checkin_lists", "events.addons"])
    _space, event, staff, ticket = ticketed_event(space=space, amount=0, ticket_capacity=ticket_capacity)
    rows = []
    for index, status in enumerate(("registered", "waitlisted", "waitlisted")):
        member = verified(f"{slug}-{index}")
        rows.append(EventRegistration.objects.create(
            event=event, member=member, name=member.username, email=member.email, phone=member.phone,
            status=status, ticket_type=ticket))
    if not active:
        ticket.is_active = False
        ticket.save(update_fields=["is_active"])
    return event, staff, ticket, rows


def _statuses(rows):
    return [EventRegistration.objects.get(pk=row.pk).status for row in rows]


def test_ticket_capacity_raise_promotes_the_waitlist_in_fifo_order():
    _event, staff, ticket, rows = _queue("tktw-cap")
    update_ticket(ticket, actor=staff, capacity=2)
    assert _statuses(rows) == ["registered", "registered", "waitlisted"]
    update_ticket(ticket, actor=staff, capacity=0)  # unlimited fills the rest
    assert _statuses(rows) == ["registered"] * 3


def test_reactivating_a_ticket_promotes_its_waitlist():
    _event, staff, ticket, rows = _queue("tktw-act", ticket_capacity=2, active=False)
    assert _statuses(rows) == ["registered", "waitlisted", "waitlisted"]
    update_ticket(ticket, actor=staff, is_active=True)
    assert _statuses(rows) == ["registered", "registered", "waitlisted"]


def test_a_rename_leaves_the_waitlist_alone():
    _event, staff, ticket, rows = _queue("tktw-name", ticket_capacity=2)
    update_ticket(ticket, actor=staff, name="Renamed")
    assert _statuses(rows) == ["registered", "waitlisted", "waitlisted"]


def test_http_ticket_capacity_raise_promotes_the_waitlist_in_fifo_order():
    _event, staff, ticket, rows = _queue("tktw-http")
    url = reverse("admin-event-ticket-detail", kwargs={"pk": ticket.pk})
    assert client_for(staff).patch(url, {"capacity": 2}, format="json").status_code == 200
    assert _statuses(rows) == ["registered", "registered", "waitlisted"]


def test_http_preview_of_a_capacity_save_promotes_nobody():
    _event, staff, ticket, rows = _queue("tktw-prev")
    url = reverse("admin-event-ticket-detail", kwargs={"pk": ticket.pk}) + "?price_drop_preview=1"
    response = client_for(staff).patch(url, {"capacity": 2}, format="json")
    assert response.status_code < 500
    assert _statuses(rows) == ["registered", "waitlisted", "waitlisted"]


def test_stub_ticket_promotion_leaves_the_waitlist_stranded(monkeypatch):
    _event, staff, ticket, rows = _queue("tktw-stub")
    monkeypatch.setattr("apps.events.services_registration_state.promote_automatically", lambda *a, **k: [])
    update_ticket(ticket, actor=staff, capacity=2)
    assert _statuses(rows) == ["registered", "waitlisted", "waitlisted"]
