"""Canonical real membership broadcasts through recipient/device quotas and worker replay."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations.models import DailyNotificationCounter, NotificationPreference as Matrix
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.notification_delivery import ensure_deliveries, send
from apps.makerspaces.notifications_p2_broadcasts import notify_broadcast
from apps.notifications.models_broadcasts import MemberBroadcast
from apps.notifications.models_preferences import NotificationPreference
from apps.notifications.models_push import MemberPushDelivery
from tests.accounts.account_factories import make_staff
from tests.notifications.test_support_m1b import push_case  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications]


def broadcast(case, settings, monkeypatch):
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.MANAGED_PLANS_ENABLED = False
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", Mock())
    case.space.enabled_modules = sorted(set(case.space.enabled_modules) | {"membership"})
    case.space.enabled_features = sorted(set(case.space.enabled_features) | {"membership.broadcasts"})
    case.space.save(update_fields=["enabled_modules", "enabled_features"])
    Matrix.objects.create(makerspace=case.space, feature="members", channel="native_push", enabled=True)
    NotificationPreference.objects.create(makerspace=case.space, user=case.user, category="members",
        channels=["native_push"], email_fallback=False)
    actor = make_staff(case.space, username="wp6-broadcast-author")
    return MemberBroadcast.objects.create(makerspace=case.space, created_by=actor,
        title="ورشة 🔧", body="Private addressed broadcast")


def emit_parent(case, row):
    notify_broadcast(row, user_id=case.user.pk, segment={})
    envelope = NotificationEnvelope.objects.get(source_kind="membership.broadcast", source_id=str(row.pk))
    assert (envelope.recipient_id, envelope.makerspace_id, envelope.context["segment"]) == (
        case.user.pk, case.space.pk, {})
    ensure_deliveries(envelope)
    return NotificationDelivery.objects.get(envelope=envelope, channel="native_push")


@pytest.mark.parametrize("push_case", ["fcm", "apns"], indirect=True)
def test_real_broadcast_max_plus_one_replay_and_next_utc_day(push_case, settings, monkeypatch):
    case = push_case
    row = broadcast(case, settings, monkeypatch)
    case.space.resource_limit_overrides = {"native_push": 1}
    case.space.save(update_fields=["resource_limit_overrides"])
    first = emit_parent(case, row)
    audit_ids = list(AuditLog.objects.values_list("pk", flat=True))
    today = timezone.now().date()
    send(first.pk)
    first.refresh_from_db()
    assert (first.state, first.attempt_count) == ("sent", 1)
    child = MemberPushDelivery.objects.get(envelope_delivery=first)
    assert (child.push_device_id, child.status, child.attempts) == (case.device.pk, "sent", 1)
    assert len(case.calls) == 1
    assert emit_parent(case, row).pk == first.pk
    send(first.pk)
    assert len(case.calls) == 1
    excess = MemberBroadcast.objects.create(makerspace=case.space, created_by=row.created_by,
        title="Second", body="Must wait for another quota day")
    second = emit_parent(case, excess)
    send(second.pk)
    second.refresh_from_db()
    assert (second.state, second.last_error, second.retryable) == ("failed", "quota_exceeded", False)
    assert MemberPushDelivery.objects.filter(envelope_delivery=second).count() == 0
    assert DailyNotificationCounter.objects.get(makerspace=case.space, channel="native_push").count == 1
    assert len(case.calls) == 1
    tomorrow = timezone.now() + timedelta(days=1)
    monkeypatch.setattr(timezone, "now", lambda: tomorrow)
    third_row = MemberBroadcast.objects.create(makerspace=case.space, created_by=row.created_by,
        title="Third", body="New day")
    third = emit_parent(case, third_row)
    send(third.pk)
    third.refresh_from_db()
    assert (third.state, third.attempt_count) == ("sent", 1)
    assert list(DailyNotificationCounter.objects.filter(makerspace=case.space,
        channel="native_push").order_by("day").values_list("count", flat=True)) == [1, 1]
    assert len(case.calls) == 2
    # 605(f): each quota day records exactly its two threshold receipts, even
    # when managed plans are off. Replay/refusal cannot add another receipt.
    delta = list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk"))
    assert [(log.action, log.makerspace_id, log.meta["quota_key"], log.meta["period"],
             log.meta["threshold"]) for log in delta] == [
        ("operations.quota_warning", case.space.pk, "daily.native_push", str(day), threshold)
        for day in (today, tomorrow.date()) for threshold in (80, 100)]


@pytest.mark.parametrize("gate", ["membership", "notifications", "membership.broadcasts", "mobile", "mobile.push"])
def test_real_source_or_transport_off_retains_history_and_restored_new_intent_sends(
        push_case, gate, settings, monkeypatch):
    case = push_case
    row = broadcast(case, settings, monkeypatch)
    parent = emit_parent(case, row)
    field = "enabled_features" if "." in gate else "enabled_modules"
    original = list(getattr(case.space, field))
    setattr(case.space, field, [key for key in original if key != gate])
    case.space.save(update_fields=[field])
    before = AuditLog.objects.count()
    send(parent.pk)
    parent.refresh_from_db()
    assert (parent.state, parent.last_error, parent.retryable) == ("skipped", "live_eligibility_changed", False)
    assert (case.calls, case.oauth_calls) == ([], [])
    assert MemberPushDelivery.objects.filter(envelope_delivery=parent).count() == 0
    row.refresh_from_db()
    assert (row.title, row.body) == ("ورشة 🔧", "Private addressed broadcast")
    assert AuditLog.objects.count() == before
    setattr(case.space, field, original)
    case.space.save(update_fields=[field])
    # A skipped intent is terminal: restoration never replays historical notifications.
    send(parent.pk)
    assert case.calls == []
    fresh = MemberBroadcast.objects.create(makerspace=case.space, created_by=row.created_by,
        title="Restored", body="Only the newly authorized intent sends")
    restored = emit_parent(case, fresh)
    send(restored.pk)
    restored.refresh_from_db()
    assert (restored.state, restored.attempt_count) == ("sent", 1)
    assert len(case.calls) == 1
    assert NotificationEnvelope.objects.filter(source_kind="membership.broadcast",
        makerspace=case.space).count() == 2


def test_real_upstream_broadcast_zero_quota_never_creates_a_device_attempt(push_case, settings, monkeypatch):
    case = push_case
    row = broadcast(case, settings, monkeypatch)
    case.space.resource_limit_overrides = {"native_push": 0}
    case.space.save(update_fields=["resource_limit_overrides"])
    parent = emit_parent(case, row)
    send(parent.pk)
    parent.refresh_from_db()
    assert (parent.state, parent.last_error, parent.attempt_count, parent.retryable) == (
        "failed", "quota_exceeded", 1, False)
    assert DailyNotificationCounter.objects.get(makerspace=case.space, channel="native_push").count == 0
    assert MemberPushDelivery.objects.filter(envelope_delivery=parent).count() == 0
    assert (case.calls, case.oauth_calls) == ([], [])
    send(parent.pk)
    parent.refresh_from_db()
    assert parent.attempt_count == 1
    assert (case.calls, case.oauth_calls) == ([], [])


@pytest.mark.django_db(transaction=True)
def test_two_real_upstream_broadcasts_compete_for_one_quota_slot(push_case, settings, monkeypatch):
    from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
    from threading import Barrier
    from django.db import close_old_connections, connection, connections
    case = push_case
    row = broadcast(case, settings, monkeypatch)
    case.space.resource_limit_overrides = {"native_push": 1}
    case.space.save(update_fields=["resource_limit_overrides"])
    first = emit_parent(case, row)
    other = MemberBroadcast.objects.create(makerspace=case.space, created_by=row.created_by,
        title="Concurrent second", body="Only one upstream recipient intent gets capacity")
    second = emit_parent(case, other)
    start = Barrier(2)

    def deliver(pk):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            start.wait(timeout=10)
            send(pk)
            return NotificationDelivery.objects.values_list("state", "last_error").get(pk=pk)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(deliver, pk) for pk in (first.pk, second.pk)]
        results = [future.result(timeout=30) for future in futures]
    assert sorted(results) == [("failed", "quota_exceeded"), ("sent", "")]
    assert DailyNotificationCounter.objects.get(makerspace=case.space, channel="native_push").count == 1
    assert list(MemberPushDelivery.objects.values_list("status", "attempts")) == [("sent", 1)]
    assert len(case.calls) == 1
