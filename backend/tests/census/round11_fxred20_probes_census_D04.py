"""The original WhatsApp probe deadline survives delayed workers and retries."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import mk_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.round11_r22a_06_census_D04 import _correlation, _leg
from tests.census.scenarios_census_D04 import EDGE, key


WINDOW = timedelta(hours=72)
DEADLINE_FIELD = "whatsapp_probe_deadline"


def legacy_window(invoke, case, patch):
    from apps.integrations.messaging.legacy_probe import UNCLAIMED_PROBE_DEADLINE
    from apps.integrations.models_contract import NotificationDelivery

    end = case.bounds[1]
    started = end - WINDOW
    cutoff = end.isoformat()
    probing = NS(state="probing", probe_started_at=started, confirmed_at=None)
    for enqueued, expected in ((started - EDGE, "unknown"), (started, cutoff),
                               (end - EDGE, cutoff), (end, "unknown"), (end + EDGE, "unknown")):
        delivery = NotificationDelivery(created_at=enqueued, attempt_count=1)
        assert invoke(delivery, probing) == expected

    delivery = NotificationDelivery(created_at=end - EDGE, attempt_count=1)
    assert invoke(delivery, probing, current_attempt=True) is UNCLAIMED_PROBE_DEADLINE
    assert invoke(delivery, None) == "unknown"
    for confirmed, expected in ((delivery.created_at - EDGE, None),
                                 (delivery.created_at, cutoff), (end, cutoff)):
        row = NS(state="confirmed", probe_started_at=started, confirmed_at=confirmed)
        assert invoke(delivery, row) == expected


def expired_snapshot(invoke, case, patch):
    end = case.bounds[1]
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        freeze(patch, at)
        assert invoke({DEADLINE_FIELD: end.isoformat()}) is due
        assert invoke({DEADLINE_FIELD: end.isoformat()}, now=at) is due
        assert invoke({DEADLINE_FIELD: None}) is False
    for malformed in ("invalid", "2024-13-01T00:00:00Z", end.replace(tzinfo=None).isoformat(), 42):
        assert invoke({DEADLINE_FIELD: malformed}) is True


def persist_window(invoke, case, patch):
    from django.db import transaction

    world, end = mk_world(case), case.bounds[1]
    for cutoff in ((end - EDGE).isoformat(), end.isoformat(), (end + EDGE).isoformat(), None, "unknown"):
        envelope = _leg(world).envelope
        envelope.routing_snapshot = {"existing": "retained", "whatsapp_fresh_claim": True}
        envelope.save(update_fields=["routing_snapshot"])
        rows = type(envelope).objects.filter(pk=envelope.pk, makerspace=world.space)
        expected = {"existing": "retained", DEADLINE_FIELD: cutoff}
        with transaction.atomic():
            assert invoke(rows, cutoff) == expected
        envelope.refresh_from_db()
        assert envelope.routing_snapshot == expected


def preserve_window(invoke, case, patch):
    world, end = mk_world(case), case.bounds[1]
    started = end - WINDOW
    freeze(patch, started)
    first = _leg(world, state="retrying", retryable=True)
    probe = _correlation(first, started, "probe_notification_delivery")
    freeze(patch, end - timedelta(hours=1))
    waiter = _leg(world, state="retrying", retryable=True, sender_key=first.sender_key,
                  recipient_phone_hash=first.recipient_phone_hash, last_error="provider_error")
    assert DEADLINE_FIELD not in waiter.envelope.routing_snapshot

    freeze(patch, end - EDGE)
    snapshot = invoke(waiter)
    assert snapshot[DEADLINE_FIELD] == end.isoformat()
    probe.delete()
    for at in (end, end + EDGE):
        freeze(patch, at)
        assert invoke(waiter) == snapshot
        waiter.envelope.refresh_from_db()
        assert waiter.envelope.routing_snapshot == snapshot

    waiter.attempt_count += 1
    assert invoke(waiter) is None
    waiter.envelope.refresh_from_db()
    assert waiter.envelope.routing_snapshot == snapshot


def finish_skipped(invoke, case, patch):
    end = case.bounds[1]
    world = mk_world(case)
    for at in (end - EDGE, end, end + EDGE):
        freeze(patch, at - timedelta(minutes=1))
        skipped = _leg(world, state="retrying", retryable=True, claim_until=end, next_attempt_at=end)
        held = _leg(world, state="held", last_error="unknown_outcome")
        accepted = _leg(world, state="accepted", accepted_at=at - EDGE)
        freeze(patch, at)
        for row in (skipped, held, accepted):
            assert invoke(row.pk, "transport_suppressed", keep_held=True) is None
            row.refresh_from_db()
        assert (skipped.state, skipped.last_error, skipped.retryable, skipped.claim_until,
                skipped.next_attempt_at, skipped.updated_at) == (
                    "skipped", "transport_suppressed", False, None, None, at)
        assert (held.state, held.last_error, held.updated_at) == ("held", "unknown_outcome", at - timedelta(minutes=1))
        assert (accepted.state, accepted.accepted_at) == ("accepted", at - EDGE)


CASES = {
    key(module, name): callable_case(key(module, name), proof)
    for module, name, proof in (
        ("integrations.messaging.correlation", "_persist_probe_deadline", persist_window),
        ("integrations.messaging.correlation", "preserve_legacy_probe_deadline", preserve_window),
        ("integrations.messaging.legacy_probe", "legacy_probe_deadline", legacy_window),
        ("integrations.messaging.legacy_probe", "probe_deadline_passed", expired_snapshot),
        ("integrations.notification_delivery_claim", "finish_skipped", finish_skipped),
    )
}
DATABASE_CASES = {operation for operation in CASES if "/legacy_probe.py::" not in operation}
