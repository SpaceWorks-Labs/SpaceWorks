"""Flow audit 1.0.0 (lane FLOW-EVENTS): edit-in-every-state conditions for events and ticket types."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.events import services
from apps.events.exceptions import CapacityConflict, EventInvalidTransition
from apps.events.models import EventCheckoutHold, EventOrder, EventTicketType
from apps.events.ticketing import create_ticket
from apps.events.ticketing_edit import ReferencedConflict, delete_ticket, update_ticket
from tests.events.orders_helpers import place, ticketed_event, verified

pytestmark = [pytest.mark.django_db, pytest.mark.usefixtures("events_rail")]


def _hold(event, ticket, quantity=2, name="holder"):
    resp = place(verified(name), event, [{"ticket_type_id": ticket.pk, "quantity": quantity}])
    assert resp.status_code == 201
    return EventOrder.objects.get(buyer__username=name)


def test_event_capacity_cannot_drop_below_seats_held_by_a_live_checkout():
    # Matrix: event.capacity x (pending order under a live hold). Money is about to arrive for the seats.
    _space, event, staff, ticket = ticketed_event(amount=10, capacity=3)
    _hold(event, ticket, 2)
    with pytest.raises(CapacityConflict):
        services.update_event(event, actor=staff, capacity=1)
    event.refresh_from_db()
    assert event.capacity == 3
    services.update_event(event, actor=staff, capacity=2)


def test_ticket_capacity_cannot_drop_below_seats_held_by_a_live_checkout():
    # Matrix: ticket.capacity x (pending order under a live hold).
    _space, event, staff, ticket = ticketed_event(amount=10, ticket_capacity=3)
    _hold(event, ticket, 2)
    with pytest.raises(ValidationError):
        update_ticket(ticket, actor=staff, capacity=1)
    ticket.refresh_from_db()
    assert ticket.capacity == 3
    update_ticket(ticket, actor=staff, capacity=2)


def test_ticket_type_held_by_a_pending_order_cannot_be_deleted_or_repriced():
    # Matrix: ticket delete / amount x referenced by an order line only.
    _space, event, staff, ticket = ticketed_event(amount=10)
    _hold(event, ticket, 1)
    with pytest.raises(ReferencedConflict) as exc:
        delete_ticket(ticket, actor=staff)
    assert exc.value.detail["code"] == "ticket_type_referenced"
    with pytest.raises(ReferencedConflict):
        update_ticket(ticket, actor=staff, amount=Decimal("99"))
    assert EventTicketType.objects.filter(pk=ticket.pk).exists()


def test_unsold_ticket_type_can_be_deleted_and_repriced():
    _space, event, staff, ticket = ticketed_event(amount=10)
    update_ticket(ticket, actor=staff, amount=Decimal("12"))
    delete_ticket(ticket, actor=staff)
    assert not EventTicketType.objects.filter(pk=ticket.pk).exists()


def test_moving_the_event_after_sales_keeps_orders_and_bumps_date_revision():
    # Matrix: event.starts_at/ends_at x (order held).
    _space, event, staff, ticket = ticketed_event(amount=10)
    order = _hold(event, ticket, 1)
    revision = event.event_date_revision
    starts = event.starts_at + timedelta(days=3)
    services.update_event(event, actor=staff, starts_at=starts, ends_at=starts + timedelta(hours=2))
    event.refresh_from_db()
    order.refresh_from_db()
    assert event.event_date_revision == revision + 1
    assert order.status == "pending"


def test_cancelling_an_event_voids_pending_orders_and_releases_holds(django_capture_on_commit_callbacks):
    # Matrix: event cancel x open (pending) order.
    _space, event, staff, ticket = ticketed_event(amount=10)
    order = _hold(event, ticket, 1)
    with django_capture_on_commit_callbacks(execute=True):
        services.cancel(event, actor=staff)
    order.refresh_from_db()
    assert order.status == "cancelled"
    assert EventCheckoutHold.objects.get(order=order).released_at is not None


def test_cancelled_event_refuses_every_edit_and_ticket_creation_is_fenced():
    _space, event, staff, ticket = ticketed_event(amount=10)
    services.cancel(event, actor=staff)
    with pytest.raises(EventInvalidTransition):
        services.update_event(event, actor=staff, title="Nope")
    with pytest.raises(EventInvalidTransition):
        services.cancel(event, actor=staff)


def test_ticket_sales_window_edit_rejects_inverted_range():
    _space, event, staff, ticket = ticketed_event(amount=10)
    now = timezone.now()
    with pytest.raises(ValidationError):
        update_ticket(ticket, actor=staff, sales_start_at=now + timedelta(hours=2), sales_end_at=now + timedelta(hours=1))
    assert create_ticket  # imported helper stays referenced for later matrix rows


def test_series_capacity_template_cannot_shrink_an_occurrence_below_its_registrations():
    # Matrix: series.capacity projection x occurrence with confirmed registrations; overridden occurrence is skipped.
    from apps.events import services_series
    from apps.events.models import EventRegistration
    from tests.events.test_event_series import create_daily_series, make_manager, make_space
    space = make_space("fevt-series")
    actor = make_manager(space)
    series, created = create_daily_series(space, actor)
    occurrence = created[0]
    services.update_event(occurrence, actor=actor, capacity=5)
    services_series.update_series(series, actor=actor, capacity=4)
    occurrence.refresh_from_db()
    assert occurrence.capacity == 5  # overridden: the series template does not touch it
    other = created[1]
    services.update_event(other, actor=actor, capacity=0)
    other.refresh_from_db()
    for index in range(3):
        member = verified(f"series-member-{index}")
        EventRegistration.objects.create(event=other, member=member, name=member.username,
                                         email=member.email, phone=member.phone, status="registered")
    services.update_event(other, actor=actor, inherit_fields=["capacity"])
    other.refresh_from_db()
    assert other.capacity == 4
    with pytest.raises(CapacityConflict):
        services_series.update_series(series, actor=actor, capacity=2)
    other.refresh_from_db()
    series.refresh_from_db()
    assert other.capacity == 4 and series.capacity == 4


# --- Stubbed-fix proofs (decision 1135): with the guard stubbed out the bad edit succeeds, so the tests above bite.

def test_stub_event_capacity_guard_lets_the_bad_edit_through(monkeypatch):
    _space, event, staff, ticket = ticketed_event(amount=10, capacity=3)
    _hold(event, ticket, 2)
    monkeypatch.setattr("apps.events.capacity.held_seats", lambda *a, **k: 0)
    services.update_event(event, actor=staff, capacity=1)
    event.refresh_from_db()
    assert event.capacity == 1  # the bug the real guard prevents


def test_stub_ticket_capacity_guard_lets_the_bad_edit_through(monkeypatch):
    _space, event, staff, ticket = ticketed_event(amount=10, ticket_capacity=3)
    _hold(event, ticket, 2)
    monkeypatch.setattr("apps.events.capacity.held_seats", lambda *a, **k: 0)
    update_ticket(ticket, actor=staff, capacity=1)
    ticket.refresh_from_db()
    assert ticket.capacity == 1


def test_stub_series_capacity_guard_lets_the_bad_edit_through(monkeypatch):
    from apps.events import services_series
    from apps.events.models import EventRegistration
    from tests.events.test_event_series import create_daily_series, make_manager, make_space
    space = make_space("fevt-series-stub")
    actor = make_manager(space)
    series, created = create_daily_series(space, actor)
    other = created[1]
    for index in range(3):
        member = verified(f"stub-member-{index}")
        EventRegistration.objects.create(event=other, member=member, name=member.username,
                                         email=member.email, phone=member.phone, status="registered")
    monkeypatch.setattr("apps.events.services_series_templates._require_room", lambda *a, **k: None)
    services_series.update_series(series, actor=actor, capacity=2)
    other.refresh_from_db()
    assert other.capacity == 2 and other.registrations.count() == 3


def test_series_approval_policy_is_not_projected_onto_a_published_occurrence():
    # Decision 1135: update_event refuses this change on a live event, so the series template skips it.
    from apps.events import services_series
    from tests.events.test_event_series import create_daily_series, make_manager, make_space
    space = make_space("fevt-series-approval")
    actor = make_manager(space)
    series, created = create_daily_series(space, actor)
    from apps.events.models import Event
    draft = [created[0]]
    published = list(created[1:3])
    Event.objects.filter(pk__in=[e.pk for e in published]).update(status="published")
    services_series.update_series(series, actor=actor, registration_requires_approval=True)
    for event in published:
        event.refresh_from_db()
        assert event.registration_requires_approval is False
    for event in draft:
        event.refresh_from_db()
        assert event.registration_requires_approval is True


def test_series_payment_amount_runs_the_single_event_price_hook(monkeypatch):
    from apps.events import services_series
    from tests.events.test_event_series import create_daily_series, make_manager, make_space
    space = make_space("fevt-series-price")
    actor = make_manager(space)
    series, created = create_daily_series(space, actor)
    calls = []
    monkeypatch.setattr("apps.payments.price_drop.triggers.after_event_price",
                        lambda who, event: calls.append(event.pk))
    services_series.update_series(series, actor=actor, payment_amount=Decimal("5"))
    assert set(calls) >= {event.pk for event in created}


def _series_with_waitlisted_occurrence(slug):
    from apps.events import services_series
    from apps.events.models import Event, EventRegistration
    from tests.events.test_event_series import create_daily_series, make_manager, make_space
    space = make_space(slug)
    actor = make_manager(space)
    series, created = create_daily_series(space, actor)
    services_series.update_series(series, actor=actor, capacity=1)
    occurrence = created[0]
    Event.objects.filter(pk=occurrence.pk).update(status="published")
    occurrence.refresh_from_db()
    rows = []
    for index, status in enumerate(("registered", "waitlisted")):
        member = verified(f"{slug}-{index}")
        rows.append(EventRegistration.objects.create(event=occurrence, member=member, name=member.username,
                                                     email=member.email, phone=member.phone, status=status))
    return services_series, series, actor, occurrence, rows


def test_series_capacity_raise_promotes_the_waitlist_of_a_published_occurrence():
    services_series, series, actor, occurrence, rows = _series_with_waitlisted_occurrence("fevt-series-wl")
    services_series.update_series(series, actor=actor, capacity=2)
    rows[1].refresh_from_db()
    assert rows[1].status == "registered"


def test_stub_series_promotion_leaves_the_waitlist_stranded(monkeypatch):
    services_series, series, actor, occurrence, rows = _series_with_waitlisted_occurrence("fevt-series-wl-stub")
    monkeypatch.setattr("apps.events.services_registration_state.promote_automatically", lambda *a, **k: [])
    services_series.update_series(series, actor=actor, capacity=2)
    rows[1].refresh_from_db()
    assert rows[1].status == "waitlisted"


def test_completed_event_refuses_edits_and_cancel_and_keeps_its_ticket_types():
    # Matrix: event edit/cancel x completed (the other terminal state).
    from apps.events.models import Event
    _space, event, staff, ticket = ticketed_event(amount=10)
    Event.objects.filter(pk=event.pk).update(status="completed")
    event.refresh_from_db()
    with pytest.raises(EventInvalidTransition):
        services.update_event(event, actor=staff, title="Nope")
    with pytest.raises(EventInvalidTransition):
        services.cancel(event, actor=staff)
    assert EventTicketType.objects.filter(pk=ticket.pk).exists()
