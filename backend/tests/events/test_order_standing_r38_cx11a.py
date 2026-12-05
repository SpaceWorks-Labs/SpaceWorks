"""R25-5: buyer-addressed adapters conceal missing/foreign objects in every switch state."""
import pytest
from django.core.cache import cache
from django.urls import reverse
from django.test import override_settings

from apps.events.models import EventOrder, EventOrderLine, EventOrderSeat
from tests.events.checkin_helpers import make_event
from tests.modules.switch_matrix_helpers import live_space

from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation  # noqa: F401
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_recipient_private_admission_r37_cx11a import addressed
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("operation,target", [
    (operation, target) for operation in ("detail", "attendees", "chase", "seat-claim")
    for target in (("peer-order", "foreign-order", "missing-order", "missing-seat", "peer-seat", "foreign-seat")
                   if operation == "seat-claim" else ("peer-order", "foreign-order", "missing-order"))])
def test_addressed_order_and_seat_standing_precedes_switch_disclosure(
        cold_event_world, monkeypatch, native, operation, target):
    world, seat, _, clients, _ = addressed(cold_event_world, "buyer_seat")
    _, peer, _, _, _ = addressed(cold_event_world, "seat")
    foreign = None
    if target.startswith("foreign"):
        with override_settings(PII_ENCRYPTION_ENABLED=False):
            space = live_space("foreign-r38-order", {"events", "membership", "member_accounts"})
            event = make_event(space)
            order = EventOrder.objects.create(makerspace=space, event=event, buyer=cold_event_world[4],
                                               status="paid", currency="USD")
            line = EventOrderLine.objects.create(order=order, kind="ticket", label="Foreign", quantity=1,
                                                 seats_per_unit=1, unit_amount=0, line_total=0)
            foreign = EventOrderSeat.objects.create(makerspace=space, event=event, order=order, line=line)
    kwargs = {"makerspace_id": world.space.pk,
              "order_id": foreign.order_id if target == "foreign-order" else peer.order_id if target == "peer-order" else seat.order_id + 999999
              if target == "missing-order" else seat.order_id}
    if operation == "seat-claim":
        kwargs["seat_id"] = foreign.pk if target == "foreign-seat" else peer.pk if target == "peer-seat" else seat.pk + 999999 if target == "missing-seat" else seat.pk
    url = reverse("member-order-" + operation, kwargs=kwargs)
    original = list(world.space.enabled_modules)
    bodies = []
    with monkeypatch.context() as blocked:
        attempts = block_all_preparation(blocked)
        for enabled in (True, False, True):
            world.space.enabled_modules = original if enabled else [value for value in original if value != "events"]
            world.space.save(update_fields=["enabled_modules"])
            before = retained(world.space)
            cache.clear()
            with no_writes(http=True):
                denied = clients[native].get(url) if operation == "detail" else clients[native].post(url, {}, format="json")
            assert response_pair(denied) == (404, "not_found"), denied.data
            bodies.append(denied.data)
            assert retained(world.space) == before and attempts == []
    assert bodies == [bodies[0]] * 3


@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("operation", ["detail", "seat-claim"])
def test_real_owner_retains_typed_disabled_refusal_and_restored_effect(cold_event_world, monkeypatch, native, operation):
    world, seat, _, clients, _ = addressed(cold_event_world, "buyer_seat")
    kwargs = {"makerspace_id": world.space.pk, "order_id": seat.order_id}
    if operation == "seat-claim":
        kwargs["seat_id"] = seat.pk
    url = reverse("member-order-" + operation, kwargs=kwargs)
    original = list(world.space.enabled_modules)
    world.space.enabled_modules = [value for value in original if value != "events"]
    world.space.save(update_fields=["enabled_modules"])
    before = retained(world.space)
    with monkeypatch.context() as blocked:
        calls = block_all_preparation(blocked)
        with no_writes(http=True):
            denied = clients[native].get(url) if operation == "detail" else clients[native].post(url, {}, format="json")
        assert response_pair(denied) == (404, "module_disabled")
        assert retained(world.space) == before and calls == []
    world.space.enabled_modules = original
    world.space.save(update_fields=["enabled_modules"])
    restored = clients[native].get(url) if operation == "detail" else clients[native].post(url, {}, format="json")
    assert response_pair(restored) == (200 if operation == "detail" else 201, None), restored.data
    if operation == "detail":
        assert restored.data["id"] == seat.order_id
    else:
        assert EventOrderSeat.objects.filter(pk=seat.pk).values_list("status", "registration_id").get() == (
            "claimed", restored.data["registration_id"])
