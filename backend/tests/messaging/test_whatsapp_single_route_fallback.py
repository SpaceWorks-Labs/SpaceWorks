from copy import copy
from datetime import timedelta
from io import BytesIO
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest
from django.db import close_old_connections, connection, connections

from apps.audit.models import AuditLog
from apps.integrations.messaging import transport
from apps.integrations.messaging.consent import grant_consent
from apps.integrations.messaging.purge import purge_user
from apps.integrations.models import NotificationPreference
from apps.integrations.models_cutover import NotificationIngress
from apps.integrations.models_endpoints import NotificationEndpoint
from apps.integrations.notification_providers import ProviderResult
from apps.integrations.notification_resolution import DeliveryTarget
from apps.integrations.notification_wa_callback_apply import WHATSAPP_FALLBACK_PENDING, reserve_pending_fallback

from apps.integrations import notification_addressed, notification_outbox, notification_resolution, reminder_routing
from apps.integrations import notification_delivery as worker
from apps.core.lock_order import lock_makerspace
from apps.operations.models_reminders import ReminderSchedule
from apps.tenant_migration.gate_runtime import tenant_write
from tests.messaging import test_whatsapp_legacy_decision
from tests.messaging.canonical_helpers import platform_sms, sms_channel
from tests.messaging.test_barrier_m1h_b import confirm
from tests.messaging.test_whatsapp_legacy_decision import (
    assert_outcome,
    transient_callback,
)
from tests.messaging.test_whatsapp_result_application import captured_fallback, post_status
from tests.support.concurrency import _BoundedThreadPoolExecutor

pytestmark = pytest.mark.django_db
whatsapp_worker = test_whatsapp_legacy_decision.whatsapp_worker


@pytest.fixture
def routed_whatsapp(whatsapp_worker, space, monkeypatch):
    harness = whatsapp_worker
    whatsapp = harness.leg("historical-read-with-sms")
    envelope = whatsapp.envelope
    schedule = ReminderSchedule.objects.create(makerspace=space, source="membership.renewal",
        subject=envelope.source_id, kind="day:0", offset_seconds=0,
        due_at=harness.clock.now, remind_at=harness.clock.now)
    envelope.source_kind, envelope.event = "membership.term", "renewal_due"
    envelope.feature, envelope.stream = "members", "membership"
    envelope.context = {**envelope.context, "reminder_id": schedule.pk}
    envelope.save(update_fields=["source_kind", "event", "feature", "stream", "context"])
    whatsapp.single_route, whatsapp.attempt_count = True, 0
    whatsapp.save(update_fields=["single_route", "attempt_count"])
    assert reminder_routing.is_single_route(envelope)

    platform_sms()
    sms_channel(space)
    targets = [DeliveryTarget("whatsapp", harness.endpoint), DeliveryTarget("sms")]
    monkeypatch.setattr(worker, "resolve", lambda envelope, **kwargs: reminder_routing.choose(
        envelope, targets, ["whatsapp", "sms"]))

    harness.send.return_value = ProviderResult(True, provider_id="wamid.original")
    harness.run(whatsapp)
    assert_outcome(whatsapp, "accepted", "")
    return whatsapp


def fail_whatsapp_retry(client, harness, whatsapp):
    transient_callback(client, harness, whatsapp)
    harness.clock.now = whatsapp.next_attempt_at
    harness.send.return_value = ProviderResult(False, error_code="invalid_endpoint")
    harness.run(whatsapp)
    assert_outcome(whatsapp, "failed", "invalid_endpoint")
    assert (whatsapp.attempt_count, whatsapp.provider_id) == (2, "")
    sms = whatsapp.envelope.deliveries.get(channel="sms")
    assert (sms.state, sms.last_error, sms.attempt_count, sms.single_route) == ("retrying", "", 0, True)
    return sms


@pytest.mark.parametrize("route", ["canonical", "legacy"])
@pytest.mark.parametrize("fallback_state, fallback_code", [
    ("skipped", "superseded_by_delivery"),
    ("accepted", ""),
    ("held", "timeout"),
])
def test_historical_read_with_a_live_reminder_fallback(
    routed_whatsapp, whatsapp_worker, client, monkeypatch, route, fallback_state, fallback_code,
):
    harness, whatsapp = whatsapp_worker, routed_whatsapp
    envelope = whatsapp.envelope
    sms_result = (ProviderResult(False, ambiguous=True, error_code="timeout") if fallback_state == "held"
                  else ProviderResult(True, provider_id="SMfallback"))
    send_sms = Mock(return_value=sms_result)
    monkeypatch.setattr(notification_addressed, "send_sms", send_sms)
    sms = fail_whatsapp_retry(client, harness, whatsapp)

    if fallback_state != "skipped":
        worker._send(sms.pk)
        sms.refresh_from_db()
        assert_outcome(sms, fallback_state, fallback_code)
        assert sms.attempt_count == 1

    timestamp = int(harness.clock.now.timestamp())
    # There is no echoed token. The first attempt is resolved by its durable provider reference.
    post_status(client, harness, {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:],
        "status": "read", "timestamp": str(timestamp)}, route)

    whatsapp.refresh_from_db()
    sms.refresh_from_db()
    assert_outcome(whatsapp, "read", "invalid_endpoint")
    assert (whatsapp.attempt_count, whatsapp.provider_id, whatsapp.claim_until, whatsapp.next_attempt_at) == (
        2, "", None, None,
    )
    assert int(whatsapp.read_at.timestamp()) == timestamp
    assert_outcome(sms, fallback_state, fallback_code)
    assert sms.provider_id == ("SMfallback" if fallback_state == "accepted" else "")
    assert (sms.claim_until, sms.next_attempt_at) == (None, None)
    assert list(envelope.deliveries.filter(single_route=True).exclude(state__in=reminder_routing.DEAD)
        .values_list("channel", flat=True)) == ["whatsapp" if fallback_state == "skipped" else "sms"]
    receipt = NotificationIngress.objects.latest("pk")
    assert (receipt.transport, receipt.state, receipt.last_error) == (route, "processed", "")

    worker._send(sms.pk)
    assert send_sms.call_count == (0 if fallback_state == "skipped" else 1)
    assert harness.send.call_count == 2


@pytest.mark.parametrize("route", ["canonical", "legacy"])
@pytest.mark.parametrize("claimed", [False, True], ids=["scheduled", "claimed"])
def test_historical_read_supersedes_only_unclaimed_sms_retry(
    routed_whatsapp, whatsapp_worker, client, monkeypatch, route, claimed,
):
    harness, whatsapp = whatsapp_worker, routed_whatsapp
    sms = fail_whatsapp_retry(client, harness, whatsapp)
    envelope = whatsapp.envelope
    grant_consent(user=envelope.recipient, makerspace_id=envelope.makerspace_id, channel="sms", action="opted_in")
    NotificationPreference.objects.update_or_create(makerspace_id=envelope.makerspace_id, feature=envelope.feature,
        channel="sms", defaults={"enabled": True})
    snapshot = notification_addressed.snapshot(envelope)
    assert snapshot is not None
    envelope.routing_snapshot = {**envelope.routing_snapshot, "sms": snapshot}
    envelope.save(update_fields=["routing_snapshot"])
    monkeypatch.setattr(notification_resolution, "eligible", lambda envelope: True)
    open_request = Mock(side_effect=HTTPError("https://api.twilio.com", 429, "Too Many Requests", {},
        BytesIO(b'{"code":20429}')))
    monkeypatch.setattr(transport.request, "build_opener", lambda *args: SimpleNamespace(open=open_request))
    worker._send(sms.pk)
    sms.refresh_from_db()
    assert_outcome(sms, "retrying", "20429", retryable=True)
    assert (sms.attempt_count, sms.provider_id, sms.ambiguous_count, sms.claim_until) == (1, "", 0, None)
    retry_at = sms.next_attempt_at
    assert retry_at > harness.clock.now
    lease = None
    if claimed:
        harness.clock.now = retry_at
        lease = worker.claim(sms.pk)
        assert lease is not None
        assert (lease.attempt_count, lease.claim_until is not None) == (2, True)

    timestamp = int(harness.clock.now.timestamp())
    post_status(client, harness, {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:],
        "status": "read", "timestamp": str(timestamp)}, route)

    whatsapp.refresh_from_db()
    sms.refresh_from_db()
    assert_outcome(whatsapp, "read", "invalid_endpoint")
    assert (whatsapp.attempt_count, whatsapp.provider_id, int(whatsapp.read_at.timestamp())) == (2, "", timestamp)
    assert whatsapp.single_route == (not claimed)
    assert list(whatsapp.envelope.deliveries.filter(single_route=True).exclude(state__in=reminder_routing.DEAD)
        .values_list("channel", flat=True)) == ["sms" if claimed else "whatsapp"]
    receipt = NotificationIngress.objects.latest("pk")
    assert (receipt.transport, receipt.state, receipt.last_error) == (route, "processed", "")
    if claimed:
        assert_outcome(sms, "retrying", "20429", retryable=True)
        assert (sms.attempt_count, sms.provider_id, sms.claim_until, sms.next_attempt_at) == (
            2, "", lease.claim_until, retry_at,
        )
    else:
        assert_outcome(sms, "skipped", "superseded_by_delivery")
        assert (sms.attempt_count, sms.provider_id, sms.claim_until, sms.next_attempt_at) == (1, "", None, None)
        harness.clock.now = retry_at
        assert worker.claim(sms.pk) is None
        worker._send(sms.pk)
        sms.refresh_from_db()
        assert_outcome(sms, "skipped", "superseded_by_delivery")
        assert sms.attempt_count == 1
    open_request.assert_called_once()


@pytest.mark.parametrize("route", ["canonical", "legacy"])
@pytest.mark.parametrize("swept", [False, True], ids=["live-claim", "swept-claim"])
def test_claimed_sms_refusal_after_whatsapp_read_is_recorded_without_retry(
    routed_whatsapp, whatsapp_worker, client, route, swept,
):
    harness, whatsapp = whatsapp_worker, routed_whatsapp
    sms = fail_whatsapp_retry(client, harness, whatsapp)
    refusal = ProviderResult(False, retryable=True, error_code="20429")
    first = worker.claim(sms.pk)
    assert first is not None
    sms = worker.record_result(first, refusal)
    assert_outcome(sms, "retrying", "20429", retryable=True)
    assert sms.next_attempt_at > harness.clock.now
    harness.clock.now = sms.next_attempt_at
    second = worker.claim(sms.pk)
    assert second is not None
    assert (second.attempt_count, second.claim_until is not None) == (2, True)

    post_status(client, harness, {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:],
        "status": "read", "timestamp": str(int(harness.clock.now.timestamp()))}, route)
    whatsapp.refresh_from_db()
    assert_outcome(whatsapp, "read", "invalid_endpoint")
    assert whatsapp.single_route is False
    assert whatsapp.envelope.routing_snapshot[reminder_routing.WHATSAPP_SETTLED] is True
    sms.refresh_from_db()
    assert_outcome(sms, "retrying", "20429", retryable=True)
    assert sms.claim_until == second.claim_until
    assert worker.resolve(whatsapp.envelope) == []

    if swept:
        harness.clock.now = second.claim_until + timedelta(seconds=1)
        assert worker.claim(sms.pk) is None
        sms.refresh_from_db()
        assert_outcome(sms, "held", "unknown_provider_outcome")
        assert sms.claim_until is None
        stale = copy(second)
        stale.claim_until -= timedelta(seconds=1)
        worker.record_result(stale, refusal)
        sms.refresh_from_db()
        assert_outcome(sms, "held", "unknown_provider_outcome")
        assert not AuditLog.objects.filter(action="notification.delivery_observed", makerspace_id=sms.makerspace_id,
            target_id=str(sms.pk), meta__provider_code="20429").exists()

    worker.record_result(second, refusal)
    sms.refresh_from_db()
    assert_outcome(sms, "skipped", "superseded_by_delivery")
    assert (sms.attempt_count, sms.provider_id, sms.claim_until, sms.next_attempt_at) == (2, "", None, None)
    assert sms.failed_at == harness.clock.now
    audit = AuditLog.objects.get(action="notification.delivery_observed", makerspace_id=sms.makerspace_id,
        target_type="integrations.notificationdelivery", target_id=str(sms.pk))
    assert audit.meta == {"channel": "sms", "state": "skipped", "provider_code": "20429"}
    assert worker.claim(sms.pk) is None
    assert worker.resolve(whatsapp.envelope) == []


@pytest.mark.parametrize("cleanup", ["retention", "channel_purge"])
def test_legacy_whatsapp_read_survives_cleanup_and_inbox_retry(routed_whatsapp, whatsapp_worker, monkeypatch, cleanup):
    from apps.integrations.messaging.purge import purge_channel
    from apps.integrations.models_contract import NotificationDelivery
    from apps.integrations.notification_retention import run_canonical_retention
    from apps.integrations.notification_tasks import _deliver_ready_envelope

    whatsapp, now = routed_whatsapp, whatsapp_worker.clock.now
    # Model a confirmed read whose legacy row predates the envelope settlement marker.
    confirm(whatsapp, phone=whatsapp.recipient_phone_hash)
    envelope = whatsapp.envelope
    envelope.processed_at = now
    envelope.save(update_fields=["processed_at"])
    NotificationDelivery.objects.filter(pk=whatsapp.pk).update(state="read", read_at=now,
        created_at=now - timedelta(days=91), provider_id="", single_route=False)
    inbox = envelope.deliveries.create(makerspace=envelope.makerspace, channel="in_app", provider="builtin",
        target_key="in_app", state="retrying", retryable=True)
    targets = [DeliveryTarget("in_app"), DeliveryTarget("sms")]
    monkeypatch.setattr(worker, "resolve", lambda current, **kwargs: reminder_routing.choose(
        current, targets, ["in_app", "sms"]))
    assert reminder_routing.WHATSAPP_SETTLED not in envelope.routing_snapshot
    assert worker.resolve(envelope) == targets[:1]

    if cleanup == "retention":
        result = run_canonical_retention(now=now)
        assert (result["deleted"], result["failed"]) == (1, 0)
    else:
        assert purge_channel(envelope.makerspace, "whatsapp")["canonical_deliveries"] == 1
    assert not NotificationDelivery.objects.filter(pk=whatsapp.pk).exists()
    envelope.refresh_from_db()
    assert envelope.routing_snapshot[reminder_routing.WHATSAPP_SETTLED] is True

    sent = []

    def send(delivery_id):
        claim = worker.claim(delivery_id)
        assert claim is not None
        sent.append(claim.channel)
        worker.record_result(claim, ProviderResult(True))

    monkeypatch.setattr(worker, "send", send)
    _deliver_ready_envelope(envelope)
    inbox.refresh_from_db()
    assert_outcome(inbox, "sent", "")
    assert sent == ["in_app"]
    assert not envelope.deliveries.filter(channel="sms").exists()


def test_recovering_pending_sms_reservation_locks_the_reminder_before_inserting(
    routed_whatsapp, whatsapp_worker, client, monkeypatch, django_capture_on_commit_callbacks,
):
    harness, whatsapp = whatsapp_worker, routed_whatsapp
    envelope = whatsapp.envelope
    enqueue = Mock()
    monkeypatch.setattr(notification_outbox, "enqueue", enqueue)
    statements = []
    lock_order = []

    def capture(execute, sql, params, many, context):
        if 'FROM "makerspaces_makerspace"' in sql and "FOR KEY SHARE" in sql:
            lock_order.append("makerspace lock")
        elif 'FROM "integrations_notificationenvelope"' in sql and "FOR NO KEY UPDATE" in sql:
            lock_order.append("envelope lock")
            statements.append("envelope lock")
        elif 'FROM "integrations_notificationdelivery"' in sql and "FOR UPDATE" in sql:
            statements.append("delivery lock")
        elif sql.startswith('INSERT INTO "integrations_notificationdelivery"') and "sms" in params:
            statements.append("sms insert")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture), django_capture_on_commit_callbacks(execute=False) as callbacks:
        post_status(client, harness, {"id": "wamid.original", "status": "failed",
            "recipient_id": harness.endpoint.destination[1:], "errors": [{"code": 131026}]}, "canonical")
    assert statements.index("envelope lock") < statements.index("delivery lock")
    assert lock_order.index("makerspace lock") < lock_order.index("envelope lock")
    callback = captured_fallback(callbacks)
    whatsapp.refresh_from_db()
    envelope.refresh_from_db()
    assert_outcome(whatsapp, "failed", "invalid_endpoint")
    receipt = NotificationIngress.objects.latest("pk")
    assert (receipt.transport, receipt.state, receipt.last_error) == ("canonical", "processed", "")
    assert envelope.routing_snapshot[WHATSAPP_FALLBACK_PENDING] is True
    assert not envelope.deliveries.filter(channel="sms").exists()

    statements.clear()
    lock_order.clear()
    with connection.execute_wrapper(capture):
        callback()
    assert statements[0] == "envelope lock"
    assert lock_order.index("makerspace lock") < lock_order.index("envelope lock")
    assert statements.count("sms insert") == 1
    assert statements.index("envelope lock") < statements.index("sms insert")
    enqueue.assert_called_once_with(envelope.pk)
    envelope.refresh_from_db()
    assert WHATSAPP_FALLBACK_PENDING not in envelope.routing_snapshot
    assert reserve_pending_fallback(envelope) is False
    sms = envelope.deliveries.get(channel="sms")
    assert_outcome(sms, "retrying", "")
    assert (sms.attempt_count, sms.single_route) == (0, True)


@pytest.mark.django_db(transaction=True)
def test_fallback_recovery_waits_for_makerspace_before_account_scrub_envelope(routed_whatsapp, space, member):
    whatsapp = routed_whatsapp
    envelope = whatsapp.envelope
    whatsapp.state, whatsapp.last_error = "failed", "invalid_endpoint"
    whatsapp.save(update_fields=["state", "last_error"])
    envelope.routing_snapshot = {**envelope.routing_snapshot, WHATSAPP_FALLBACK_PENDING: True}
    envelope.save(update_fields=["routing_snapshot"])
    first_lock, acquired_space = Event(), Event()
    order = []

    def capture(execute, sql, params, many, context):
        if 'FROM "makerspaces_makerspace"' in sql and "FOR KEY SHARE" in sql:
            order.append("makerspace")
            first_lock.set()
            result = execute(sql, params, many, context)
            acquired_space.set()
            return result
        if 'FROM "integrations_notificationenvelope"' in sql and "FOR NO KEY UPDATE" in sql:
            order.append("envelope")
            first_lock.set()
        return execute(sql, params, many, context)

    def recover():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            with connection.execute_wrapper(capture):
                return reserve_pending_fallback(envelope)
        finally:
            connections.close_all()

    with _BoundedThreadPoolExecutor(max_workers=1) as pool:
        with tenant_write(space.pk):
            lock_makerspace(space.pk, role="write")
            recovery = pool.submit(recover)
            assert first_lock.wait(10)
            assert order == ["makerspace"]
            assert not acquired_space.is_set()
            purge_user(member, space.pk)
        assert recovery.result(timeout=10) is False

    assert acquired_space.is_set()
    whatsapp.refresh_from_db()
    assert_outcome(whatsapp, "failed", "invalid_endpoint")
    assert whatsapp.endpoint_id is None
    envelope.refresh_from_db()
    assert envelope.routing_snapshot == {}
    assert not envelope.deliveries.filter(channel="sms").exists()


@pytest.mark.parametrize("route", ["canonical", "legacy"])
def test_nonrouted_whatsapp_callback_and_endpoint_purge_lock_envelope_first(whatsapp_worker, client, space, member, route):
    harness = whatsapp_worker
    whatsapp = harness.leg("nonrouted-cleanup")
    whatsapp.attempt_count = 0
    whatsapp.save(update_fields=["attempt_count"])
    harness.run(whatsapp)
    assert_outcome(whatsapp, "accepted", "")
    assert whatsapp.single_route is False
    statements = []

    def capture(execute, sql, params, many, context):
        if 'FROM "integrations_notificationenvelope"' in sql and "FOR NO KEY UPDATE" in sql:
            statements.append("envelope")
        elif 'FROM "integrations_notificationdelivery"' in sql and "FOR UPDATE" in sql:
            statements.append("delivery")
        return execute(sql, params, many, context)

    with connection.execute_wrapper(capture):
        post_status(client, harness, {"id": whatsapp.provider_id, "status": "read",
            "recipient_id": harness.endpoint.destination[1:]}, route)
    assert statements == ["envelope", "delivery"]
    receipt = NotificationIngress.objects.latest("pk")
    assert (receipt.transport, receipt.state, receipt.last_error) == (route, "processed", "")
    whatsapp.refresh_from_db()
    assert_outcome(whatsapp, "read", "")
    assert whatsapp.endpoint_id == harness.endpoint.pk

    statements.clear()
    with connection.execute_wrapper(capture):
        purge_user(member, space.pk)
    assert statements == ["envelope", "delivery"]
    whatsapp.refresh_from_db()
    assert_outcome(whatsapp, "read", "")
    assert whatsapp.endpoint_id is None
    assert not NotificationEndpoint.objects.filter(pk=harness.endpoint.pk).exists()
