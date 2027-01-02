"""Channel history survives off/on; terminal delivery replay never contacts a provider."""
from unittest.mock import Mock

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest
from apps.integrations.dispatch_channels import _deliver_notification
from apps.integrations.models import NotificationDeliveryLog
from tests.return_helpers import make_accepted_request, make_product, make_space
from tests.p2_n_hw.conftest import equipment  # noqa: F401
from tests.test_channel_provider_failures import BOT_TOKEN, _destination, _log, _space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_telegram,
              pytest.mark.area_slack, pytest.mark.area_mattermost, pytest.mark.area_discord,
              pytest.mark.area_webhook]


@pytest.mark.parametrize("channel", ["telegram", "slack", "mattermost", "discord", "webhook"])
def test_room_off_then_restored_new_delivery_preserves_secrets_and_terminal_history(channel, settings, monkeypatch):
    settings.TELEGRAM_BOT_TOKEN = BOT_TOKEN
    space = _space("wp6-room-channel", channel)
    destination = _destination(space, channel)
    stored = type(destination).objects.filter(pk=destination.pk).values().get()
    queued = _log(space, destination)
    transport = Mock(return_value=True)
    for path in ("apps.integrations.telegram.send_message", "apps.integrations.webhooks.send_webhook",
                 "apps.integrations.webhooks.send_signed_webhook"):
        monkeypatch.setattr(path, transport)
    space.enabled_modules = [key for key in space.enabled_modules if key != channel]
    space.save(update_fields=["enabled_modules"])
    audits = AuditLog.objects.count()
    _deliver_notification(queued)
    queued.refresh_from_db()
    assert (queued.status, queued.error, queued.attempts, queued.sent_at) == (
        "skipped", "notification_channel_module_disabled", 0, None)
    transport.assert_not_called()
    history = NotificationDeliveryLog.objects.filter(pk=queued.pk).values().get()
    assert type(destination).objects.filter(pk=destination.pk).values().get() == stored
    space.enabled_modules.append(channel)
    space.save(update_fields=["enabled_modules"])
    _deliver_notification(queued)
    transport.assert_not_called()
    assert NotificationDeliveryLog.objects.filter(pk=queued.pk).values().get() == history
    fresh = _log(space, destination)
    _deliver_notification(fresh)
    fresh.refresh_from_db()
    assert (fresh.status, fresh.error, fresh.attempts) == ("sent", "", 1)
    assert fresh.sent_at is not None
    transport.assert_called_once()
    retained = NotificationDeliveryLog.objects.filter(pk=fresh.pk).values().get()
    _deliver_notification(fresh)
    assert NotificationDeliveryLog.objects.filter(pk=fresh.pk).values().get() == retained
    assert transport.call_count == 1
    assert AuditLog.objects.count() == audits


@pytest.mark.parametrize("decision", ["accept", "reject", "issue", "return", "../accept", "قبول🔧"])
def test_secret_authenticated_anonymous_telegram_callback_is_inert_even_on_replay(decision, settings):
    settings.TELEGRAM_WEBHOOK_SECRET = "wp6-secret"
    cache.clear()
    space = make_space("wp6-callback")
    request = make_accepted_request(space, make_product(space), 1)
    before = HardwareRequest.objects.filter(pk=request.pk).values().get()
    audits = list(AuditLog.objects.order_by("pk").values())
    logs = list(NotificationDeliveryLog.objects.order_by("pk").values())
    payload = {"callback_query": {"from": {"id": 42}, "data": f"{decision}:{request.pk}"}}
    client = APIClient()
    for _ in range(2):
        response = client.post("/api/v1/integrations/telegram/webhook", payload,
            format="json", HTTP_X_TELEGRAM_BOT_API_SECRET_TOKEN="wp6-secret")
        assert (response.status_code, response.json()) == (200, {"detail": "Ignored."})
        assert HardwareRequest.objects.filter(pk=request.pk).values().get() == before
        assert list(AuditLog.objects.order_by("pk").values()) == audits
        assert list(NotificationDeliveryLog.objects.order_by("pk").values()) == logs


@pytest.mark.parametrize("channel", ["telegram", "slack", "mattermost", "discord", "webhook"])
@pytest.mark.parametrize("gate", ["channel", "request_workflow"])
def test_real_hardware_producer_retains_room_intent_off_and_new_intent_sends_after_restore(
        equipment, channel, gate, settings, monkeypatch):
    from apps.hardware_requests.notifications_p2_requests import notify_request
    from apps.integrations.models_endpoints import ChannelConfiguration

    c = equipment
    settings.CELERY_TASK_ALWAYS_EAGER = True
    settings.TELEGRAM_BOT_TOKEN = BOT_TOKEN
    c.space.enabled_modules = sorted(set(c.space.enabled_modules) | {channel})
    c.space.save(update_fields=["enabled_modules"])
    ChannelConfiguration.objects.update_or_create(makerspace=c.space, channel=channel,
        defaults={"provider": channel, "enabled": True, "room_enabled": True})
    destination = _destination(c.space, channel)
    destination_before = type(destination).objects.filter(pk=destination.pk).values().get()
    transport = Mock(return_value=True)
    for path in ("apps.integrations.telegram.send_message", "apps.integrations.webhooks.send_webhook",
                 "apps.integrations.webhooks.send_signed_webhook"):
        monkeypatch.setattr(path, transport)
    row = HardwareRequest.objects.create(makerspace=c.space, requester=c.owner,
        status="accepted", accepted_by=c.manager)
    retained_request = HardwareRequest.objects.filter(pk=row.pk).values().get()
    audits = list(AuditLog.objects.exclude(action="notification.intent_created").order_by("pk").values())
    assert notify_request(row, "accepted").scheduled is True
    first = NotificationDeliveryLog.objects.get(makerspace=c.space, channel=channel,
        payload__equipment_source="hardware.request", payload__source_id=str(row.pk))
    assert (first.status, first.destination_id, first.event) == ("pending", destination.pk, "accepted")
    original = list(c.space.enabled_modules)
    c.space.enabled_modules.remove(channel if gate == "channel" else gate)
    c.space.save(update_fields=["enabled_modules"])
    _deliver_notification(first)
    first.refresh_from_db()
    assert (first.status, first.error, first.attempts, first.sent_at) == (
        "skipped", "notification_channel_module_disabled" if gate == "channel"
        else "equipment_source_no_longer_eligible", 0, None)
    transport.assert_not_called()
    retained_log = NotificationDeliveryLog.objects.filter(pk=first.pk).values().get()
    assert type(destination).objects.filter(pk=destination.pk).values().get() == destination_before
    c.space.enabled_modules = original
    c.space.save(update_fields=["enabled_modules"])
    _deliver_notification(first)
    # Re-emitting the SAME domain revision does not resurrect the skipped intent.
    assert notify_request(row, "accepted").scheduled is True
    assert NotificationDeliveryLog.objects.filter(makerspace=c.space, channel=channel,
        payload__equipment_source="hardware.request", payload__source_id=str(row.pk)).count() == 1
    assert NotificationDeliveryLog.objects.filter(pk=first.pk).values().get() == retained_log
    transport.assert_not_called()
    second = HardwareRequest.objects.create(makerspace=c.space, requester=c.owner,
        status="accepted", accepted_by=c.manager)
    assert notify_request(second, "accepted").scheduled is True
    fresh = NotificationDeliveryLog.objects.get(makerspace=c.space, channel=channel,
        payload__equipment_source="hardware.request", payload__source_id=str(second.pk))
    _deliver_notification(fresh)
    fresh.refresh_from_db()
    assert (fresh.status, fresh.error, fresh.attempts, fresh.destination_id) == ("sent", "", 1, destination.pk)
    transport.assert_called_once()
    _deliver_notification(fresh)
    assert transport.call_count == 1
    assert HardwareRequest.objects.filter(pk=row.pk).values().get() == retained_request
    assert type(destination).objects.filter(pk=destination.pk).values().get() == destination_before
    # notification_outbox records "notification.intent_created" for every hardware.request intent (an intended
    # outbox effect of notify_request); the producer must add no other audit row.
    assert list(AuditLog.objects.exclude(action="notification.intent_created").order_by("pk").values()) == audits
