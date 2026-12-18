"""A recovered claim can be held while the original worker rechecks routing."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.integrations import notification_addressed, notification_delivery, notification_tasks
from apps.integrations.messaging.consent import grant_consent
from apps.integrations.models_messaging_consent import MessagingRecipientCorrelation
from apps.notifications.models_preferences import NotificationPreference
from tests.messaging.canonical_helpers import (
    platform_sms, platform_whatsapp, sms_channel, verified_endpoint, whatsapp_channel,
)
from tests.notifications_contract.conftest import contract  # noqa: F401

pytestmark = pytest.mark.django_db


@pytest.fixture
def queued_delivery(contract):
    def queue(channel):
        user, space = contract.user, contract.space
        user.phone_e164 = "+14155552671"
        # Changing the number clears its previous verification stamp.
        user.save(update_fields=["phone_e164"])
        user.phone_verified_at = timezone.now()
        user.save(update_fields=["phone_verified_at"])
        if channel == "sms":
            platform_sms()
            sms_channel(space)
            grant_consent(user=user, makerspace_id=space.pk, channel="sms", action="opted_in")
        elif channel == "whatsapp":
            platform_whatsapp()
            verified_endpoint(user, whatsapp_channel(space))
        NotificationPreference.objects.create(
            makerspace=space, user=user, category="hardware_requests", channels=[channel], email_fallback=True,
        )
        envelope = contract.envelope()
        row = notification_delivery.ensure_deliveries(envelope).get()
        assert (row.channel, row.state, row.last_error, row.attempt_count) == (channel, "retrying", "", 0)
        return row

    return queue


def send_while_sweep_recovers(row, monkeypatch, resolve_after_hold):
    resolve = notification_delivery.resolve
    swept = False

    def recover_then_resolve(envelope, *, fallback):
        nonlocal swept
        if swept:
            return resolve(envelope, fallback=fallback)
        swept = True
        row.refresh_from_db()
        now = timezone.now()
        assert row.attempt_count == 1 and row.claim_until is not None and row.claim_until > now
        after_expiry = row.claim_until + timedelta(seconds=1)
        patch.setattr(timezone, "now", lambda: after_expiry)
        notification_tasks.sweep_notification_outbox()
        schedule.assert_called_once_with(envelope.pk)
        # The swept envelope's worker meets the expired lease at claim time.
        assert notification_delivery.claim(row.pk) is None
        row.refresh_from_db()
        assert (row.state, row.last_error, row.attempt_count, row.claim_until) == (
            "held", "unknown_provider_outcome", 1, None,
        )
        return resolve_after_hold(envelope, fallback=fallback)

    schedule = Mock()
    with monkeypatch.context() as patch:
        patch.setattr(notification_tasks.deliver_envelope, "delay", schedule)
        patch.setattr(notification_delivery, "resolve", recover_then_resolve)
        notification_delivery.send(row.pk)


@pytest.mark.parametrize("channel,state,error,email_legs", [
    pytest.param("sms", "skipped", "live_eligibility_changed", [("retrying", "", 0)], id="sms"),
    pytest.param("whatsapp", "skipped", "live_eligibility_changed", [("retrying", "", 0)], id="whatsapp"),
])
def test_withdrawn_consent_during_claim_recovery(queued_delivery, monkeypatch, channel, state, error, email_legs):
    row = queued_delivery(channel)
    resolve = notification_delivery.resolve
    sms_dispatch, endpoint_dispatch = Mock(), Mock()
    monkeypatch.setattr(notification_addressed, "send_sms", sms_dispatch)
    monkeypatch.setattr(notification_delivery, "provider_for", endpoint_dispatch)

    def withdraw_then_resolve(envelope, *, fallback):
        grant_consent(
            user=envelope.recipient, makerspace_id=envelope.makerspace_id, channel=channel, action="opted_out",
        )
        return resolve(envelope, fallback=fallback)

    send_while_sweep_recovers(row, monkeypatch, withdraw_then_resolve)

    row.refresh_from_db()
    assert (row.state, row.last_error, row.attempt_count, row.retryable, row.claim_until) == (
        state, error, 1, False, None,
    )
    sms_dispatch.assert_not_called()
    endpoint_dispatch.assert_not_called()
    notification_delivery.fallback_if_exhausted(row.envelope)
    email_rows = row.envelope.deliveries.filter(channel="email")
    assert list(email_rows.values_list("state", "last_error", "attempt_count")) == email_legs


def test_sweep_held_telegram_skips_on_integration_mismatch(queued_delivery, contract, monkeypatch):
    row = queued_delivery("telegram")
    assert row.endpoint_id == contract.endpoint.pk
    row.integration_generation = contract.endpoint.integration_generation + 1
    row.save(update_fields=["integration_generation"])

    send_while_sweep_recovers(row, monkeypatch, notification_delivery.resolve)

    row.refresh_from_db()
    assert (row.state, row.last_error, row.attempt_count, row.retryable, row.claim_until) == (
        "skipped", "integration_changed", 1, False, None,
    )
    assert contract.fake.calls == []


def test_sweep_held_whatsapp_retries_interrupted_probe_preparation(queued_delivery, monkeypatch):
    row = queued_delivery("whatsapp")
    prepare = Mock(wraps=notification_delivery.prepare_claimed_whatsapp)
    dispatch = Mock()
    monkeypatch.setattr(notification_delivery, "prepare_claimed_whatsapp", prepare)
    monkeypatch.setattr(notification_delivery, "provider_for", dispatch)

    send_while_sweep_recovers(row, monkeypatch, notification_delivery.resolve)

    prepare.assert_called_once()
    row.refresh_from_db()
    assert (row.state, row.last_error, row.attempt_count, row.retryable, row.claim_until) == (
        "retrying", "provider_error", 0, True, None,
    )
    assert row.next_attempt_at is not None
    assert MessagingRecipientCorrelation.objects.count() == 0
    dispatch.assert_not_called()
