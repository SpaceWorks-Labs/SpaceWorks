"""R1-3: a non-idempotent chat attempt is quarantined in every profile."""
from tests.support.concurrency import _BoundedThreadPoolExecutor as ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import close_old_connections, connections
from django.utils import timezone

from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.notification_delivery import claim, ensure_deliveries, fallback_if_exhausted, record_result, send
from apps.integrations.notification_providers import ProviderResult
from apps.notifications.models_preferences import NotificationPreference
from tests.notifications_contract.conftest import contract  # noqa: F401

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_notifications]
CHATS = ("telegram", "slack", "mattermost", "discord")


@pytest.fixture(autouse=True)
def hold_dispatch_until_the_test_claims(monkeypatch):
    # transaction=True runs on_commit immediately; the test owns the first attempt.
    monkeypatch.setattr("apps.integrations.notification_outbox.enqueue", lambda *_: None)


def delivery(c, channel="telegram"):
    c.config.channel = c.config.provider = channel
    c.config.save(update_fields=["channel", "provider"])
    c.endpoint.channel = c.endpoint.provider = channel
    c.endpoint.save(update_fields=["channel", "provider"])
    NotificationPreference.objects.create(makerspace=c.space, user=c.user,
        category="hardware_requests", channels=[channel], email_fallback=True)
    envelope = c.envelope()
    # Resolution still uses live module, endpoint, generation and preference checks.
    ensure_deliveries(envelope)
    row = envelope.deliveries.get(channel=channel)
    assert (row.state, row.attempt_count, row.claim_until) == ("retrying", 0, None)
    assert c.fake.calls == []
    return row


@pytest.mark.parametrize("profile", ["full", "free"])
@pytest.mark.parametrize("channel", CHATS)
@pytest.mark.parametrize("error", ["timeout", "provider_error"])
def test_unknown_chat_acceptance_is_held_without_fallback(contract, monkeypatch, settings, profile, channel, error):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = profile
    from apps.integrations.notification_providers import PROVIDERS
    monkeypatch.setitem(PROVIDERS, (channel, channel), lambda _: contract.fake)
    monkeypatch.setattr("apps.integrations.dispatch_channels.channel_module_blocks", lambda *_: False)
    row = delivery(contract, channel)
    attempted = claim(row.pk)
    assert attempted.attempt_count == 1
    outcome = record_result(attempted, ProviderResult(False, retryable=True, error_code=error, ambiguous=True))
    assert (outcome.state, outcome.last_error, outcome.attempt_count, outcome.ambiguous_count,
        outcome.retryable, outcome.claim_until, outcome.next_attempt_at) == ("held", error, 1, 1, False, None, None)
    fallback_if_exhausted(row.envelope)
    send(row.pk)
    assert contract.fake.calls == []
    assert list(row.envelope.deliveries.values_list("channel", "state")) == [(channel, "held")]


@pytest.mark.parametrize("profile", ["full", "free"])
@pytest.mark.parametrize("channel", CHATS)
def test_dead_worker_lease_is_quarantined_by_concurrent_recovery(contract, settings, profile, channel, monkeypatch):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = profile
    from apps.integrations.notification_providers import PROVIDERS
    monkeypatch.setitem(PROVIDERS, (channel, channel), lambda _: contract.fake)
    monkeypatch.setattr("apps.integrations.dispatch_channels.channel_module_blocks", lambda *_: False)
    row = delivery(contract, channel)
    attempted = claim(row.pk)
    NotificationDelivery.objects.filter(pk=row.pk).update(claim_until=timezone.now() - timedelta(seconds=1))
    def recover():
        close_old_connections()
        try:
            return claim(row.pk)
        finally:
            connections.close_all()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: recover(), range(2), timeout=30)) == [None, None]
    row.refresh_from_db()
    assert (row.state, row.last_error, row.attempt_count, row.retryable, row.claim_until) == (
        "held", "unknown_provider_outcome", 1, False, None)
    assert contract.fake.calls == []
    # A late acceptance from that exact attempt may settle the quarantine.
    settled = record_result(attempted, ProviderResult(True, "accepted-before-death"))
    assert (settled.state, settled.provider_id, settled.attempt_count) == ("accepted", "accepted-before-death", 1)
    assert claim(row.pk) is None


@pytest.mark.parametrize("response", [TimeoutError(), {"ok": True, "result": {}}])
def test_real_telegram_timeout_or_missing_id_is_sent_once(contract, monkeypatch, settings, response):
    import io
    import json
    from apps.integrations.notification_providers import PROVIDERS
    from apps.integrations.notification_telegram import TelegramProvider
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    contract.endpoint.destination = contract.endpoint.provider_subject = "1234567"
    contract.endpoint.save(update_fields=["destination", "provider_subject"])
    contract.config.set_credentials({"bot_token": "123:abc"})
    contract.config.save(update_fields=["credentials"])
    monkeypatch.setitem(PROVIDERS, ("telegram", "telegram"), TelegramProvider)
    calls = []
    def post(request, timeout):
        calls.append(json.loads(request.data))
        if isinstance(response, Exception):
            raise response
        stream = io.BytesIO(json.dumps(response).encode())
        stream.status = 200
        return stream
    monkeypatch.setattr("apps.integrations.notification_telegram_transport.request.urlopen", post)
    row = delivery(contract)
    for _ in range(3):
        send(row.pk)
    row.refresh_from_db()
    assert calls == [{"chat_id": "1234567", "text": "Loan\nYour loan changed."}]  # the subject is the title (52b24946b)
    assert (row.state, row.last_error, row.attempt_count, row.retryable) == ("held", "timeout", 1, False)
    assert row.envelope.deliveries.filter(channel="email").count() == 0


def test_explicit_chat_rejection_can_retry(contract):
    row = delivery(contract)
    attempted = claim(row.pk)
    result = record_result(attempted, ProviderResult(False, retryable=True, error_code="rate_limited"))
    assert (result.state, result.last_error, result.attempt_count, result.retryable) == ("retrying", "rate_limited", 1, True)
