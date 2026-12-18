from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.integrations import notification_delivery, notification_personal_quiet, notification_sources
from apps.integrations.messaging.correlation import preserve_legacy_probe_deadline
from apps.integrations.messaging.legacy_probe import PROBE_WINDOW, UNKNOWN_PROBE_DEADLINE, WHATSAPP_PROBE_DEADLINE
from apps.integrations.messaging.protections import recipient_hash
from apps.integrations.models import MessagingRecipientCorrelation
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.notification_addressed import prepare_whatsapp
from apps.integrations.notification_delivery import claim
from apps.integrations.notification_providers import ProviderResult, safe_error
from apps.integrations.notification_wa_meta_http import error_result as meta_error_result
from apps.integrations.notification_wa_twilio_http import failure as twilio_failure
from tests.messaging.canonical_helpers import envelope, platform_whatsapp, verified_endpoint, whatsapp_channel
from tests.messaging.test_barrier_m1h_b import confirm, held_back, wa_leg


def legacy_waiter(space, member):
    waiting = held_back(wa_leg(space, member, "legacy-waiter"))
    assert (waiting.state, waiting.last_error, waiting.retryable, waiting.attempt_count) == (
        "retrying", "identity_unconfirmed", True, 0,
    )
    envelope = waiting.envelope
    envelope.routing_snapshot.pop(WHATSAPP_PROBE_DEADLINE)
    envelope.save(update_fields=["routing_snapshot"])
    return waiting


def overwrite_wait_error(waiting):
    pending = claim(waiting.pk)
    assert pending is not None
    waiting = notification_delivery.record_result(pending, ProviderResult(False, retryable=True, error_code="provider_error"))
    assert (waiting.state, waiting.last_error, waiting.retryable, waiting.attempt_count) == (
        "retrying", "provider_error", True, 1,
    )
    assert WHATSAPP_PROBE_DEADLINE not in waiting.envelope.routing_snapshot
    return waiting


def allow_worker_target(monkeypatch, *, endpoint=None):
    target = SimpleNamespace(channel="whatsapp", endpoint=endpoint)
    monkeypatch.setattr(notification_delivery, "resolve", lambda *args, **kwargs: [target])
    monkeypatch.setattr(notification_delivery, "eligible", lambda envelope: True)
    monkeypatch.setattr(notification_delivery, "target_eligible", lambda *args: True)
    monkeypatch.setattr(notification_personal_quiet, "until", lambda *args: None)


@pytest.mark.django_db
def test_replacement_confirmation_cannot_release_waiter_past_original_probe_deadline(space, member, monkeypatch):
    started = now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    first = wa_leg(space, member, "first-probe")
    assert prepare_whatsapp(first) is True
    now = started + timedelta(hours=71)
    waiting = held_back(wa_leg(space, member, "old-waiter"))
    assert (waiting.state, waiting.last_error, waiting.retryable) == ("retrying", "identity_unconfirmed", True)

    now = started + timedelta(hours=72)
    replacement = wa_leg(space, member, "replacement-probe")
    assert prepare_whatsapp(replacement) is True
    recent = held_back(wa_leg(space, member, "new-waiter"))
    confirm(replacement, alias="replacement-alias")
    row = MessagingRecipientCorrelation.objects.get()
    assert (row.state, row.probe_notification_delivery_id, row.confirmed_at) == ("confirmed", replacement.pk, now)

    now += timedelta(minutes=5)
    assert claim(waiting.pk) is None
    waiting.refresh_from_db()
    assert (waiting.state, waiting.last_error, waiting.retryable, waiting.attempt_count) == (
        "skipped", "identity_unconfirmed", False, 0,
    )
    assert claim(waiting.pk) is None
    recent_claim = claim(recent.pk)
    assert recent_claim is not None
    assert prepare_whatsapp(recent_claim) is True


@pytest.mark.django_db
def test_quiet_hours_cannot_erase_the_barrier_for_a_legacy_waiter(space, member, monkeypatch):
    started = now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    first = wa_leg(space, member, "first-probe")
    assert prepare_whatsapp(first) is True
    now = started + timedelta(hours=71)
    waiting = legacy_waiter(space, member)

    quiet_end = started + timedelta(hours=73)
    allow_worker_target(monkeypatch)
    monkeypatch.setattr(notification_personal_quiet, "until",
                        lambda envelope, channel, at: quiet_end if at < quiet_end else None)
    render = Mock()
    monkeypatch.setattr(notification_sources, "render", render)
    notification_delivery._send(waiting.pk)
    waiting.refresh_from_db()
    assert (waiting.state, waiting.last_error, waiting.next_attempt_at) == ("retrying", "quiet_hours", quiet_end)
    assert waiting.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == (started + PROBE_WINDOW).isoformat()

    now = started + timedelta(hours=72)
    replacement = wa_leg(space, member, "replacement-probe")
    assert prepare_whatsapp(replacement) is True
    confirm(replacement, alias="replacement-alias")

    now = quiet_end
    notification_delivery._send(waiting.pk)
    waiting.refresh_from_db()
    assert (waiting.state, waiting.last_error, waiting.retryable) == ("skipped", "identity_unconfirmed", False)
    assert waiting.claim_until is None and waiting.next_attempt_at is None
    assert claim(waiting.pk) is None
    render.assert_not_called()


@pytest.mark.django_db
def test_legacy_deadline_survives_retryable_failure_before_probe_check(space, member, monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    started = now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    first = wa_leg(space, member, "first-probe")
    assert prepare_whatsapp(first) is True
    now = started + timedelta(hours=70)
    waiting = legacy_waiter(space, member)

    snapshots_at_render = []

    def retryable_render_failure(envelope):
        envelope.refresh_from_db(fields=["routing_snapshot"])
        snapshots_at_render.append(envelope.routing_snapshot.get(WHATSAPP_PROBE_DEADLINE))
        raise RuntimeError("Rendering failed before the probe check.")

    allow_worker_target(monkeypatch)
    monkeypatch.setattr(notification_sources, "render", retryable_render_failure)
    now = started + timedelta(hours=71)
    notification_delivery._send(waiting.pk)
    waiting.refresh_from_db()
    assert (waiting.state, waiting.last_error, waiting.retryable, waiting.attempt_count) == (
        "retrying", "provider_error", True, 0,
    )

    now = started + timedelta(hours=72)
    replacement = wa_leg(space, member, "replacement-probe")
    assert prepare_whatsapp(replacement) is True
    confirm(replacement, alias="replacement-alias")
    row = MessagingRecipientCorrelation.objects.get()
    assert (row.state, row.probe_notification_delivery_id, row.confirmed_at) == ("confirmed", replacement.pk, now)

    now += timedelta(minutes=5)
    assert claim(waiting.pk) is None
    waiting.refresh_from_db()
    assert (waiting.state, waiting.last_error, waiting.retryable, waiting.attempt_count) == (
        "skipped", "identity_unconfirmed", False, 0,
    )
    assert claim(waiting.pk) is None
    assert snapshots_at_render == [(started + timedelta(hours=72)).isoformat()]


@pytest.mark.django_db
@pytest.mark.parametrize("replacement_exists", [False, True])
@pytest.mark.parametrize("overwritten_error", [False, True])
@pytest.mark.parametrize("captured", [False, True], ids=["lost-history", "retained-start"])
def test_worker_expires_legacy_waiter_without_original_probe(
    space, member, monkeypatch, replacement_exists, overwritten_error, captured,
):
    started = now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    assert prepare_whatsapp(wa_leg(space, member, "first-probe")) is True
    now = started + timedelta(hours=71)
    waiting = legacy_waiter(space, member)
    if overwritten_error:
        now = waiting.next_attempt_at
        waiting = overwrite_wait_error(waiting)
    if captured:
        snapshot = preserve_legacy_probe_deadline(waiting)
        assert snapshot[WHATSAPP_PROBE_DEADLINE] == (started + PROBE_WINDOW).isoformat()

    now = started + PROBE_WINDOW
    assert now < waiting.created_at + PROBE_WINDOW
    expected_probe_ids = []
    if replacement_exists:
        replacement = wa_leg(space, member, "replacement-probe")
        assert prepare_whatsapp(replacement) is True
        confirm(replacement, alias="replacement-alias")
        row = MessagingRecipientCorrelation.objects.get()
        assert (row.state, row.probe_notification_delivery_id, row.confirmed_at) == ("confirmed", replacement.pk, now)
        expected_probe_ids = [replacement.pk]
    else:
        MessagingRecipientCorrelation.objects.all().delete()

    def unexpected_render(envelope):
        pytest.fail("An expired waiter reached rendering.")

    allow_worker_target(monkeypatch)
    monkeypatch.setattr(notification_sources, "render", unexpected_render)
    notification_delivery._send(waiting.pk)
    waiting.refresh_from_db()
    assert (waiting.state, waiting.last_error, waiting.retryable) == ("skipped", "identity_unconfirmed", False)
    assert waiting.claim_until is None and waiting.next_attempt_at is None
    assert claim(waiting.pk) is None
    expected_deadline = (started + PROBE_WINDOW).isoformat() if captured else UNKNOWN_PROBE_DEADLINE
    assert waiting.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == expected_deadline
    assert list(MessagingRecipientCorrelation.objects.values_list(
        "probe_notification_delivery_id", flat=True,
    )) == expected_probe_ids


@pytest.mark.django_db
@pytest.mark.parametrize("confirmed_after_hours, retry_after_hours, sendable", [
    (71, 71, True), (71, 73, False), (72, 72, False),
])
@pytest.mark.parametrize("overwritten_error", [False, True])
def test_legacy_waiter_enforces_original_cutoff(
    space, member, monkeypatch, confirmed_after_hours, retry_after_hours, sendable, overwritten_error,
):
    started = now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    first = wa_leg(space, member, "first-probe")
    assert prepare_whatsapp(first) is True
    now = started + timedelta(hours=70)
    waiting = legacy_waiter(space, member)
    if overwritten_error:
        now = waiting.next_attempt_at
        waiting = overwrite_wait_error(waiting)

    now = started + timedelta(hours=confirmed_after_hours)
    confirm(first, alias="original-alias")
    row = MessagingRecipientCorrelation.objects.get()
    assert (row.state, row.probe_notification_delivery_id, row.confirmed_at) == ("confirmed", first.pk, now)

    now = started + timedelta(hours=retry_after_hours)
    pending = claim(waiting.pk)
    assert pending is not None
    assert prepare_whatsapp(pending) is sendable
    pending.envelope.refresh_from_db()
    assert pending.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == (started + timedelta(hours=72)).isoformat()
    if not sendable:
        pending.refresh_from_db()
        assert (pending.state, pending.last_error, pending.retryable) == ("skipped", "identity_unconfirmed", False)
        assert claim(waiting.pk) is None


@pytest.mark.django_db
@pytest.mark.parametrize("provider, result, last_error", [
    pytest.param("meta", meta_error_result(429, {}), "rate_limited", id="meta-429"),
    pytest.param("twilio", twilio_failure(429), "rate_limited", id="twilio-429"),
    pytest.param("meta", meta_error_result(503, {"error": {"code": 2}}), "unavailable", id="meta-503-code-2"),
])
def test_legacy_definitive_rejection_skips_with_lost_probe_history(space, member, monkeypatch, provider, result, last_error):
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    if provider == "twilio":
        config = whatsapp_channel(space, provider="twilio", integration_identity="twilio-whatsapp", credentials={
            "account_sid": "AC" + "a" * 32, "auth_token": "b" * 32,
            "whatsapp_sender": "+14155550100", "public_base_url": "https://api.example.test",
        })
    else:
        platform_whatsapp()
        config = whatsapp_channel(space)
    endpoint = verified_endpoint(member, config)
    endpoint.last_inbound_at = now
    endpoint.save(update_fields=["last_inbound_at"])
    retry_at = now + timedelta(minutes=2)
    delivery = NotificationDelivery.objects.create(
        makerspace=space, envelope=envelope(space, member, key="legacy-rejection", source_kind="migration.history"),
        channel="whatsapp", target_key="whatsapp", endpoint=endpoint, provider=provider, sender_key=config.sender_key,
        recipient_phone_hash=recipient_hash("phone", member.phone_e164),
        integration_generation=endpoint.integration_generation, integration_identity=endpoint.integration_identity,
        last_error=safe_error(result), retryable=result.retryable, ambiguous_count=int(result.ambiguous),
        attempt_count=1, next_attempt_at=retry_at,
    )
    assert (delivery.state, delivery.last_error, delivery.retryable, delivery.ambiguous_count, delivery.provider_id) == (
        "retrying", last_error, True, 0, "",
    )
    assert WHATSAPP_PROBE_DEADLINE not in delivery.envelope.routing_snapshot
    assert not MessagingRecipientCorrelation.objects.exists()

    send_to_provider = Mock()
    monkeypatch.setattr(notification_delivery, "provider_for", lambda config: SimpleNamespace(send=send_to_provider))
    allow_worker_target(monkeypatch, endpoint=endpoint)
    for checked_at in (now, retry_at):
        now = checked_at
        notification_delivery._send(delivery.pk)
        delivery.refresh_from_db()
        assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count, delivery.provider_id) == (
            "skipped", "identity_unconfirmed", False, 1, "",
        )
        assert delivery.claim_until is None and delivery.next_attempt_at is None
        assert delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == UNKNOWN_PROBE_DEADLINE
    assert not MessagingRecipientCorrelation.objects.exists()
    send_to_provider.assert_not_called()


@pytest.mark.django_db
def test_first_attempt_render_error_retries_with_claimed_probe_cutoff(space, member, monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    delivery = wa_leg(space, member, "fresh-render-error")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    now += timedelta(minutes=1)
    deadline = now + PROBE_WINDOW
    snapshots_at_render = []

    def render_failure(envelope):
        envelope.refresh_from_db(fields=["routing_snapshot"])
        snapshots_at_render.append(envelope.routing_snapshot.get(WHATSAPP_PROBE_DEADLINE))
        raise RuntimeError("Rendering failed before any provider request.")

    allow_worker_target(monkeypatch)
    monkeypatch.setattr(notification_sources, "render", render_failure)
    for _ in range(2):
        notification_delivery._send(delivery.pk)
        delivery.refresh_from_db()
        assert (delivery.state, delivery.last_error, delivery.retryable, delivery.attempt_count) == (
            "retrying", "provider_error", True, 0,
        )
        assert delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == deadline.isoformat()
        assert not MessagingRecipientCorrelation.objects.exists()
        now = delivery.next_attempt_at
    assert snapshots_at_render == [deadline.isoformat()] * 2
