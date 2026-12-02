"""Booking linkage replays the durable decision, never a second link or debt."""
from uuid import uuid4

import pytest
from django.urls import reverse

from apps.bookings.models import Booking
from apps.events.models_booking_decision import EventBookingDecision
from tests.census.adapters.d02_http import request
from tests.census.effects_census_D02 import unchanged
from tests.census.fixtures_census_D02 import no_network, replay_world  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events, pytest.mark.area_bookings]
CASES = {"apps.events.views_booking_decision.EventBookingDecisionView:POST": ("same", "changed")}


@pytest.mark.parametrize("attempt", ["same", "changed"])
def test_booking_decision_replays_and_conflicts_on_another_real_booking(replay_world, attempt):
    world = replay_world
    event, room = world.objects["event"], world.objects["room"]
    event.capacity, room.capacity = 1, 10
    event.save(update_fields=["capacity"])
    room.save(update_fields=["capacity"])
    bookings = [Booking.objects.create(space=room, member=world.actor, name="Census borrower",
        email=world.actor.email, starts_at=event.starts_at, ends_at=event.ends_at,
        status=Booking.Status.PENDING) for _ in range(2)]  # a pending room is what publish_check warns about (223 g)
    world.space.refresh_from_db()
    epochs = world.space.loan_context_generations
    url = reverse("admin-event-booking-link", kwargs={"makerspace_id": world.space.pk, "event_id": event.pk})
    command = request(world, url, values={"operation_id": str(uuid4()), "expected_generation": None,
        "expected_revision": 0, "expected_events_epoch": epochs["events"],
        "expected_bookings_epoch": epochs["bookings"], "confirm_billing_owner": "booking",
        "existing_booking_id": bookings[0].pk})
    different = command.changed({"existing_booking_id": bookings[1].pk})
    first = command.send()
    assert (first.status_code, first.data.get("code")) == (201, None), first.data
    decision = EventBookingDecision.objects.get(makerspace=world.space, operation_id=command.body["operation_id"])
    assert (decision.creator_id, decision.event_id, decision.booking_id) == (world.actor.pk, event.pk, bookings[0].pk)
    world.space.refresh_from_db(fields=["loan_context_generations"])
    assert first.data == {"generation": decision.generation, "revision": 1,
        "events_epoch": world.space.loan_context_generations["events"],
        "bookings_epoch": world.space.loan_context_generations["bookings"], "state": "linked",
        "booking_id": bookings[0].pk, "billing_owner": "booking", "replayed": False,
        "warnings": [{"code": "venue_pending"}]}
    before = command.effects()
    replay = command.send()
    assert (replay.status_code, replay.data) == (200, {**first.data, "replayed": True})
    unchanged(before)
    if attempt == "changed":
        refused = different.send()
        assert (refused.status_code, refused.data.get("code")) == (409, "operation_conflict")
        unchanged(before)
