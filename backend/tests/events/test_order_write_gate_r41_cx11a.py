"""Decision 591(c): every member order WRITE requires events.orders; order READS stay events-gated.

Off: each write route answers exactly 404 feature_disabled before any write, in the
browser and the native transport. On again: the same request succeeds. The member's
own order history (list and detail) stays readable while events.orders is off.
"""
from datetime import time, timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from apps.events import services_series
from apps.events.models import EventOrder, EventOrderLine, EventOrderSeat, EventPassType
from apps.events.services_series_lifecycle import publish_series
from apps.events.ticketing import create_ticket

from tests.events.orders_helpers import (
    l6_space, make_staff, order_payment, place, settings_for, settle_offline, ticketed_event, verified,
)
from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db, pytest.mark.area_events]
ROUTES = ("place", "attendees", "chase", "cancel", "seat-claim", "change-type", "pass")


def _space_url(space, name, **kwargs):
    return reverse(name, kwargs={"makerspace_id": space.pk, **kwargs})


def _free_order(capture, quantity=2):
    space, event, staff, ticket = ticketed_event(amount=0)
    buyer = verified("buyer")
    with capture(execute=True):
        assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": quantity}]).status_code == 201
    return space, buyer, EventOrder.objects.get()


def _world(route, capture):
    """-> (space, buyer, url, body, expected restored status, restored check)."""
    if route == "place":
        space, event, _staff, ticket = ticketed_event(amount=0)
        url = reverse("member-event-orders", kwargs={"makerspace_id": space.pk, "event_id": event.pk})
        return space, verified("buyer"), url, {"tickets": [{"ticket_type_id": ticket.pk, "quantity": 1}]}, 201, \
            lambda data: EventOrder.objects.filter(pk=data["order"]["id"], status="paid").count() == 1
    if route in ("attendees", "chase"):
        space, buyer, order = _free_order(capture)
        seat = order.seats.get(status="unclaimed")
        url = _space_url(space, "member-order-" + route, order_id=order.pk)
        if route == "chase":
            EventOrderSeat.objects.filter(pk=seat.pk).update(attendee_email="pal@example.test",
                invited_at=timezone.now() - timedelta(days=2))
            return space, buyer, url, {}, 200, lambda data: EventOrderSeat.objects.get(pk=seat.pk).reminded_at is not None
        return space, buyer, url, {"assignments": {str(seat.pk): "pal@example.test"}}, 200, \
            lambda data: EventOrderSeat.objects.get(pk=seat.pk).attendee_email == "pal@example.test"
    if route == "cancel":
        space, event, _staff, ticket = ticketed_event(amount=12)
        buyer = verified("buyer")
        assert place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}]).status_code == 201
        order = EventOrder.objects.get(status="pending")
        return space, buyer, _space_url(space, "member-order-cancel", order_id=order.pk), {}, 200, \
            lambda data: EventOrder.objects.get(pk=order.pk).status == "cancelled"
    if route == "seat-claim":
        space, event, _staff, _ticket = ticketed_event(amount=0)
        buyer = verified("buyer")
        order = EventOrder.objects.create(makerspace=space, event=event, buyer=buyer, status="paid", currency="USD")
        line = EventOrderLine.objects.create(order=order, kind="ticket", label="General", quantity=1,
                                             seats_per_unit=1, unit_amount=0, line_total=0)
        seat = EventOrderSeat.objects.create(makerspace=space, event=event, order=order, line=line)
        return space, buyer, _space_url(space, "member-order-seat-claim", order_id=order.pk, seat_id=seat.pk), {}, 201, \
            lambda data: EventOrderSeat.objects.get(pk=seat.pk).registration_id == data["registration_id"]
    if route == "change-type":
        space, event, staff, ticket = ticketed_event(amount=10)
        settings_for(event, type_changes_allowed=True)
        buyer = verified("buyer")
        place(buyer, event, [{"ticket_type_id": ticket.pk, "quantity": 1}])
        with capture(execute=True):
            settle_offline(order_payment(EventOrder.objects.get()), staff)
        registration = buyer.event_registrations.get()
        cheaper = create_ticket(event, actor=staff, name="Student", amount=Decimal(4))
        return space, buyer, _space_url(space, "member-ticket-change-type", pk=registration.pk), \
            {"ticket_type_id": cheaper.pk}, 200, \
            lambda data: data["status"] == "changed" and buyer.event_registrations.get().ticket_type_id == cheaper.pk
    space = l6_space()
    staff = make_staff(space)
    series, _ = services_series.create_series(
        makerspace=space, actor=staff, title="Weekly club", description="", location="",
        registration_audience="accounts", recurrence_timezone="UTC",
        dtstart_local_date=(timezone.now() + timedelta(days=1)).date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=60, is_public=True)
    publish_series(series, actor=staff)
    pass_type = EventPassType.objects.create(makerspace=space, series=series, name="Season", amount=Decimal(30))
    return space, verified("buyer"), _space_url(space, "member-series-passes", series_id=series.pk), \
        {"pass_type_id": pass_type.pk}, 201, lambda data: EventOrder.objects.filter(series=series, kind="pass").count() == 1


def _orders(space, on):
    features = set(space.enabled_features) - {"events.orders"}
    space.enabled_features = sorted(features | ({"events.orders"} if on else set()))
    space.save(update_fields=["enabled_features"])


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("route", ROUTES)
def test_order_write_refuses_with_orders_off_before_any_write_and_works_again(
        route, native, django_capture_on_commit_callbacks):
    space, buyer, url, body, status, restored = _world(route, django_capture_on_commit_callbacks)
    client = member_client(buyer, native)
    _orders(space, on=False)
    for _ in range(2):  # a retry is refused the same way
        with no_writes(http=True):
            denied = client.post(url, body, format="json")
        assert response_pair(denied) == (404, "feature_disabled"), denied.data
    _orders(space, on=True)
    with django_capture_on_commit_callbacks(execute=True):
        allowed = client.post(url, body, format="json")
    assert response_pair(allowed) == (status, None), allowed.data
    assert restored(allowed.data)


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_own_order_history_stays_readable_with_orders_off(native, django_capture_on_commit_callbacks):
    space, buyer, order = _free_order(django_capture_on_commit_callbacks)
    _orders(space, on=False)
    client = member_client(buyer, native)
    listed = client.get(_space_url(space, "member-orders"))
    assert response_pair(listed) == (200, None), listed.data
    assert [row["id"] for row in listed.data["results"]] == [order.pk]
    detail = client.get(_space_url(space, "member-order-detail", order_id=order.pk))
    assert response_pair(detail) == (200, None), detail.data
    assert (detail.data["id"], [seat["status"] for seat in detail.data["seats"]]) == (order.pk, ["claimed", "unclaimed"])
    other = member_client(verified("other"), native)
    assert response_pair(other.get(_space_url(space, "member-order-detail", order_id=order.pk))) == (404, "not_found")
