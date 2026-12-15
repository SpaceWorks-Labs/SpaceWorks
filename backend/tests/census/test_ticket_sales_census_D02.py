"""A series purchase and a ticket change replay their owner-scoped receipt."""
from datetime import time, timedelta
from decimal import Decimal

import pytest
from apps.events.passes import save_pass_type
from django.urls import reverse
from django.utils import timezone
from tests.census.adapters.d02_replay import prepare_replay, world_for
from tests.census.adapters.d02_telemetry import for_request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network  # noqa: F401
from tests.census.inventory_census_D07 import answer
from tests.events.orders_helpers import (
    l6_space,
    make_staff,
    place,
    settings_for,
    ticketed_event,
    verified,
)

from apps.audit.models import AuditLog
from apps.events import services_series
from apps.events.models import EventCommandReceipt, EventOrder, EventRegistration
from apps.events.services_series_lifecycle import publish_series
from apps.events.ticketing import create_ticket

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_audit]
CASES = (
    "apps.events.views_ticketing_claims.MemberSeriesPassView:POST",
    "apps.events.views_ticketing_claims.TicketTypeChangeView:POST",
)


def command(space, buyer, url, transport, values):
    world = world_for(space, buyer)
    request = prepare_replay(world, url, transport=transport, values=values)
    selected = "HTTP_X_MAKERSPACE_ID" in world.clients[transport]._credentials
    request.telemetry = for_request(world, url, request.prepared.world.native_grant, selected=selected)
    receipts = EventCommandReceipt.objects.filter(actor=buyer, operation_uuid=request.headers["HTTP_IDEMPOTENCY_KEY"])
    assert not receipts.exists()
    return request, receipts


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_pass_purchase_replays_one_order_and_keeps_one_registration_per_occurrence(transport):
    space = l6_space("d02-series-pass")
    staff = make_staff(space)
    buyer = verified("d02-pass-buyer")
    series, _ = services_series.create_series(
        makerspace=space, actor=staff, title="D02 workshop series", description="", location="",
        registration_audience="accounts", recurrence_timezone="UTC", is_public=True,
        dtstart_local_date=(timezone.now() + timedelta(days=2)).date(), dtstart_local_time=time(10),
        recurrence_rule="FREQ=DAILY;COUNT=2", duration_minutes=60,
    )
    publish_series(series, actor=staff)
    first_pass = save_pass_type(series, actor=staff, name="First pass", amount=Decimal("0.00"), is_active=True)
    second_pass = save_pass_type(series, actor=staff, name="Second pass", amount=Decimal("0.00"), is_active=True)
    path = reverse("member-series-passes", kwargs={"makerspace_id": space.pk, "series_id": series.pk})
    request, receipts = command(space, buyer, path, transport, {"pass_type_id": first_pass.pk})
    changed = request.changed({"pass_type_id": second_pass.pk})
    orders = EventOrder.objects.filter(makerspace=space, series=series, buyer=buyer)
    audits = AuditLog.objects.filter(makerspace=space, actor=buyer, action="event.pass_order_created")
    assert orders.count() == audits.count() == 0

    first = request.send()
    assert answer(first) == (201, None), first.data
    order = orders.get()
    assert (first.data["order"]["id"], order.kind, order.status, order.total) == (
        order.pk, "pass", "paid", Decimal("0.00"))
    assert order.lines.get().pass_type_id == first_pass.pk
    occurrence_ids = list(series.occurrences.order_by("starts_at").values_list("pk", flat=True))
    assert len(occurrence_ids) == 2
    assert list(order.seats.order_by("event__starts_at").values_list(
        "event_id", "registration__member_id", "registration__status")) == [
            (event_id, buyer.pk, "registered") for event_id in occurrence_ids]
    receipt = receipts.get()
    assert (receipt.event_id, receipt.response_reference) == (occurrence_ids[0], {"order_id": order.pk})
    assert (audits.get().target_id, audits.get().meta) == (
        str(order.pk), {"order_id": order.pk, "series_id": series.pk, "occurrences": 2})

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (201, None) and replay.data == first.data
    refused = changed.send()
    assert answer(refused) == (409, "idempotency_conflict"), refused.data
    assert orders.count() == audits.count() == receipts.count() == 1
    unchanged(before)


@pytest.mark.parametrize("transport", ["browser", "native"])
def test_ticket_type_change_replays_one_switch_and_refuses_a_different_target(transport):
    space, event, staff, original = ticketed_event(l6_space("d02-ticket-type"), amount=0)
    settings_for(event, type_changes_allowed=True, transfer_cutoff_hours=0)
    buyer = verified("d02-ticket-owner")
    placed = place(buyer, event, [{"ticket_type_id": original.pk, "quantity": 1}])
    assert answer(placed) == (201, None), placed.data
    registration = EventRegistration.objects.get(event=event, member=buyer)
    assert (registration.status, registration.ticket_type_id) == ("registered", original.pk)
    version = registration.version
    replacement = create_ticket(event, actor=staff, name="Replacement", amount=Decimal("0.00"))
    alternative = create_ticket(event, actor=staff, name="Alternative", amount=Decimal("0.00"))
    path = reverse("member-ticket-change-type", kwargs={"makerspace_id": space.pk, "pk": registration.pk})
    request, receipts = command(space, buyer, path, transport, {"ticket_type_id": replacement.pk})
    changed = request.changed({"ticket_type_id": alternative.pk})
    audits = AuditLog.objects.filter(makerspace=space, actor=buyer, action="event.ticket_type_changed")
    assert not audits.exists()

    first = request.send()
    assert answer(first) == (200, None), first.data
    assert first.data == {"status": "changed", "registration_id": registration.pk, "order": None, "checkout_url": ""}
    registration.refresh_from_db()
    assert (registration.version, registration.ticket_type_id) == (version + 1, replacement.pk)
    assert receipts.get().response_reference == {"order_id": None, "status": "changed"}
    audit = audits.get()
    assert (audit.target_id, audit.meta["before"], audit.meta["after"], audit.meta["proposed"]) == (
        str(registration.pk), original.pk, replacement.pk, False)
    assert not EventOrder.objects.filter(source_registration=registration).exists()

    before = request.effects()
    replay = request.send()
    assert answer(replay) == (200, None) and replay.data == first.data
    refused = changed.send()
    assert answer(refused) == (409, "idempotency_conflict"), refused.data
    assert audits.count() == receipts.count() == 1
    unchanged(before)
