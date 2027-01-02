from datetime import timedelta
from threading import Event

import pytest
from django.db import close_old_connections, connection, connections, transaction
from django.utils import timezone

from apps.integrations.messaging.purge import purge_channel
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.notification_retention import run_canonical_retention
from tests.messaging.canonical_helpers import envelope
from tests.support.concurrency import _BoundedThreadPoolExecutor


@pytest.mark.django_db
@pytest.mark.parametrize("cleanup", ["retention", "channel_purge"])
def test_cleanup_locks_single_route_envelope_before_delivery(space, member, cleanup):
    if connection.vendor != "postgresql":
        pytest.skip("PostgreSQL row-lock SQL required")
    now = timezone.now()
    intent = envelope(space, member, key="cleanup-routed-sms")
    intent.processed_at = now
    intent.save(update_fields=["processed_at"])
    row = NotificationDelivery.objects.create(makerspace=space, envelope=intent, channel="sms",
        target_key="sms", provider="twilio", single_route=True, state="skipped")
    rows = NotificationDelivery.objects.filter(pk=row.pk)
    rows.update(created_at=now - timedelta(days=91))
    statements = []

    def capture(execute, sql, params, many, context):
        if 'FROM "integrations_notificationenvelope"' in sql and "FOR NO KEY UPDATE" in sql:
            statements.append(("envelope lock", "SKIP LOCKED" in sql))
        elif 'FROM "integrations_notificationdelivery"' in sql and "FOR UPDATE" in sql:
            statements.append(("delivery lock", "SKIP LOCKED" in sql))
        return execute(sql, params, many, context)

    skips_locked = cleanup == "retention"
    with connection.execute_wrapper(capture):
        if skips_locked:
            assert run_canonical_retention(now=now, limit=1) == {
                "deleted": 1, "receipts": 0, "skipped": 0, "failed": 0,
            }
        else:
            assert purge_channel(space, "sms")["canonical_deliveries"] == 1

    assert statements == [("envelope lock", skips_locked), ("delivery lock", skips_locked)]
    assert not rows.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("busy_row", ["envelope", "delivery"])
def test_retention_fills_limit_after_skipping_locked_oldest_row(space, member, busy_row):
    now = timezone.now()

    def expired_leg(key, age):
        intent = envelope(space, member, key=key)
        intent.processed_at = now
        intent.save(update_fields=["processed_at"])
        row = NotificationDelivery.objects.create(makerspace=space, envelope=intent, channel="sms",
            target_key="sms", provider="twilio", state="skipped")
        NotificationDelivery.objects.filter(pk=row.pk).update(created_at=now - timedelta(days=age))
        return row

    oldest = expired_leg("retention-oldest", 92)
    next_row = expired_leg("retention-next", 91)
    model, pk = ((NotificationEnvelope, oldest.envelope_id) if busy_row == "envelope"
                 else (NotificationDelivery, oldest.pk))
    held, release = Event(), Event()

    def hold_oldest():
        close_old_connections()
        try:
            with transaction.atomic():
                model.objects.select_for_update().get(pk=pk)
                held.set()
                assert release.wait(10)
        finally:
            connections.close_all()

    with _BoundedThreadPoolExecutor(max_workers=1) as pool:
        lock = pool.submit(hold_oldest)
        try:
            assert held.wait(10)
            assert run_canonical_retention(now=now, limit=1) == {
                "deleted": 1, "receipts": 0, "skipped": 0, "failed": 0,
            }
            assert NotificationDelivery.objects.filter(pk=oldest.pk).exists()
            assert not NotificationDelivery.objects.filter(pk=next_row.pk).exists()
        finally:
            release.set()
        lock.result(timeout=10)

    assert run_canonical_retention(now=now, limit=1) == {
        "deleted": 1, "receipts": 0, "skipped": 0, "failed": 0,
    }
    assert not NotificationDelivery.objects.filter(pk=oldest.pk).exists()
