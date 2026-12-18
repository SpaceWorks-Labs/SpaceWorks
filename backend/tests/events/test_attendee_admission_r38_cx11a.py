"""R25-2: buyer assignment/chasing uses orders admission and the shared locks."""
from datetime import timedelta

import pytest
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from apps.core.lock_order import makerspace_write_boundary
from apps.audit.models import AuditLog
from apps.events.models import EventOrderSeat
from tests.events.admission_support_r37_cx11a import loss_at
from tests.events.preparation_helpers_r18_cx11a import cold_event_world, block_all_preparation  # noqa: F401
from tests.events.test_preparation_refusals_r16_cx11a import retained
from tests.events.test_recipient_private_admission_r37_cx11a import addressed
from tests.modules.switch_matrix_object_helpers import response_pair
from tests.modules.test_switch_matrix_objects_ev_support import no_writes

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_events]


@pytest.mark.parametrize("operation", ["assign_attendees", "chase"])
@pytest.mark.parametrize("key", ["events", "events.orders"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
@pytest.mark.parametrize("phase", ["entry", "shared", "locked"])
def test_attendee_commands_recheck_switches_before_any_subsequent_private_work(
        cold_event_world, monkeypatch, operation, key, native, phase):
    world, seat, _, clients, _ = addressed(cold_event_world, "buyer_seat")
    old = timezone.now() - timedelta(days=2)
    EventOrderSeat.objects.filter(pk=seat.pk).update(invited_at=old)
    before_row = EventOrderSeat.objects.filter(pk=seat.pk).values().get()
    field = "enabled_features" if "." in key else "enabled_modules"
    original = list(getattr(world.space, field))
    def change():
        setattr(world.space, field, [value for value in original if value != key])
        with makerspace_write_boundary((world.space.pk,), role="write", pii_tenants=()):
            world.space.save(update_fields=[field])
    url = reverse("member-order-attendees" if operation == "assign_attendees" else "member-order-chase",
        kwargs={"makerspace_id": world.space.pk, "order_id": seat.order_id})
    body = {"assignments": {str(seat.pk): "new-attendee@example.test"}} if operation == "assign_attendees" else {}
    def send():
        cache.clear()
        return clients[native].post(url, body, format="json")
    before = retained(world.space)
    if phase == "entry":
        change()
        with monkeypatch.context() as blocked:
            attempts = block_all_preparation(blocked)
            with no_writes(http=True):
                denied = send()
            assert attempts == []
    else:
        with loss_at(monkeypatch, world, "orders_attendees." + operation, phase, change):
            denied = send()
    assert response_pair(denied) == (404, "feature_disabled" if "." in key else "module_disabled"), denied.data
    assert EventOrderSeat.objects.filter(pk=seat.pk).values().get() == before_row
    assert retained(world.space) == before
    setattr(world.space, field, original)
    world.space.save(update_fields=[field])
    restored = send()
    assert response_pair(restored) == (200, None), restored.data
    after = EventOrderSeat.objects.filter(pk=seat.pk).values().get()
    assert after["claim_token_digest"] != before_row["claim_token_digest"]
    assert AuditLog.objects.filter(makerspace=world.space, action="event.seat_invited", target_id=seat.order_id).count() == 1
    if operation == "assign_attendees":
        assert AuditLog.objects.filter(makerspace=world.space, action="event.order_attendees_updated").count() == 1
        assert after["reminded_at"] is None
    else:
        assert after["reminded_at"] is not None
