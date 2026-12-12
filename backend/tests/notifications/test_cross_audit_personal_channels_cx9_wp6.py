"""Removing a chat module retains history but permanently invalidates its old proof."""
from datetime import datetime

import pytest

from apps.audit.models import AuditLog
from apps.integrations.models_contract import NotificationDelivery, NotificationEnvelope
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
from apps.integrations.notification_delivery import ensure_deliveries, send
from apps.integrations.notification_providers import PROVIDERS
from apps.integrations.notification_resolution import resolve
from apps.notifications.models_preferences import NotificationPreference
from tests.notifications_contract.conftest import contract  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_telegram,
              pytest.mark.area_slack, pytest.mark.area_mattermost, pytest.mark.area_discord]


@pytest.mark.parametrize("channel", ["telegram", "slack", "mattermost", "discord"])
@pytest.mark.parametrize("gate", ["channel", "notifications"])
def test_chat_uninstall_rotates_only_proof_and_never_replays_retained_private_intent(
        contract, channel, gate, monkeypatch):
    c = contract
    # The source/provider seam is deterministic; module policy and database proof
    # invalidation are real, including the 0045 PostgreSQL trigger.
    c.space.enabled_modules = sorted(set(c.space.enabled_modules) | {"notifications", channel})
    c.space.save(update_fields=["enabled_modules"])
    c.config.channel, c.config.provider = channel, channel
    c.config.set_credentials({"token": "wp6-private-token"})
    c.config.save()
    c.endpoint.channel, c.endpoint.provider = channel, channel
    c.endpoint.save()
    monkeypatch.setitem(PROVIDERS, (channel, channel), lambda _config: c.fake)
    preference = NotificationPreference.objects.create(makerspace=c.space, user=c.user,
        category="hardware_requests", channels=[channel], email_fallback=False)
    envelope = c.envelope()
    assert [(target.channel, target.endpoint.pk) for target in resolve(envelope)] == [(channel, c.endpoint.pk)]
    ensure_deliveries(envelope)
    delivery = NotificationDelivery.objects.get(envelope=envelope, channel=channel)
    config_before = ChannelConfiguration.objects.filter(pk=c.config.pk).values().get()
    endpoint_before = NotificationEndpoint.objects.filter(pk=c.endpoint.pk).values().get()
    preference_before = NotificationPreference.objects.filter(pk=preference.pk).values().get()
    envelope_before = NotificationEnvelope.objects.filter(pk=envelope.pk).values().get()
    audits = list(AuditLog.objects.order_by("pk").values())
    original = list(c.space.enabled_modules)
    c.space.enabled_modules.remove(channel if gate == "channel" else "notifications")
    c.space.save(update_fields=["enabled_modules"])
    c.config.refresh_from_db()
    c.endpoint.refresh_from_db()
    assert ChannelConfiguration.objects.filter(pk=c.config.pk).values().get() == {
        **config_before, "generation": config_before["generation"] + 1}
    assert isinstance(c.endpoint.revoked_at, datetime)
    assert NotificationEndpoint.objects.filter(pk=c.endpoint.pk).values().get() == {
        **endpoint_before, "verification_state": "revoked", "revoked_at": c.endpoint.revoked_at}
    send(delivery.pk)
    delivery.refresh_from_db()
    assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count) == (
        "skipped", "live_eligibility_changed", False, 1)
    assert c.fake.calls == []
    retained = NotificationDelivery.objects.filter(pk=delivery.pk).values().get()
    endpoint_retained = NotificationEndpoint.objects.filter(pk=c.endpoint.pk).values().get()
    config_retained = ChannelConfiguration.objects.filter(pk=c.config.pk).values().get()
    c.space.enabled_modules = original
    c.space.save(update_fields=["enabled_modules"])
    # Reinstallation restores the integration, never the person's revoked consent.
    assert resolve(envelope) == []
    ensure_deliveries(envelope)
    send(delivery.pk)
    fresh = c.envelope(event="issued")
    ensure_deliveries(fresh)
    assert fresh.deliveries.count() == 0
    assert c.fake.calls == []
    assert NotificationDelivery.objects.filter(pk=delivery.pk).values().get() == retained
    assert NotificationEndpoint.objects.filter(pk=c.endpoint.pk).values().get() == endpoint_retained
    assert ChannelConfiguration.objects.filter(pk=c.config.pk).values().get() == config_retained
    assert NotificationPreference.objects.filter(pk=preference.pk).values().get() == preference_before
    assert NotificationEnvelope.objects.filter(pk=envelope.pk).values().get() == envelope_before
    assert list(AuditLog.objects.order_by("pk").values()) == audits
