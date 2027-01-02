import logging
from contextlib import nullcontext
from copy import copy
from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

import pytest
from django.db import connection
from django.utils import timezone

from apps.integrations import notification_delivery as worker
from apps.integrations import (
    notification_document_dispatch, notification_personal_quiet, notification_projection, notification_quotas,
    notification_resolution, notification_sources, notification_wa_meta_http, notification_wa_twilio_http,
)
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS
from apps.integrations.messaging import correlation
from apps.integrations.messaging.consent import grant_consent
from apps.integrations.messaging.legacy_probe import PROBE_WINDOW, UNKNOWN_PROBE_DEADLINE, WHATSAPP_PROBE_DEADLINE
from apps.integrations.messaging.protections import recipient_hash
from apps.integrations.models import MessagingRecipientCorrelation
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.models_cutover import NotificationIngress, NotificationProviderReference
from apps.integrations.models_endpoints import WhatsAppTemplate
from apps.integrations.notification_addressed import prepare_whatsapp
from apps.integrations.notification_providers import ProviderResult
from apps.integrations.notification_quotas import reserve
from apps.integrations.notification_wa_documents import meta_document
from apps.integrations.notification_wa_meta import MetaWhatsAppProvider
from apps.integrations.notification_wa_meta_reference import client_reference
from apps.integrations.notification_wa_twilio import TwilioWhatsAppProvider
from tests.messaging.canonical_helpers import envelope, platform_whatsapp, verified_endpoint, whatsapp_channel
from tests.messaging.test_barrier_m1h_b import confirm, held_back, stop, wa_leg
from tests.messaging.test_webhooks_m1h_b import meta_document as webhook_document, meta_post
from tests.messaging.test_whatsapp_probe_deadline import allow_worker_target

pytestmark = pytest.mark.django_db


def remove_deadline(delivery):
    envelope = delivery.envelope
    envelope.refresh_from_db(fields=["routing_snapshot"])
    envelope.routing_snapshot.pop(WHATSAPP_PROBE_DEADLINE, None)
    envelope.save(update_fields=["routing_snapshot"])


@pytest.fixture
def whatsapp_worker(space, member, monkeypatch, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    platform_whatsapp()
    config = whatsapp_channel(space)
    endpoint = verified_endpoint(member, config)
    clock = SimpleNamespace(now=timezone.now())
    monkeypatch.setattr(timezone, "now", lambda: clock.now)
    send = Mock(return_value=ProviderResult(True, provider_id="wamid.new"))
    monkeypatch.setattr(worker, "provider_for", lambda config: SimpleNamespace(send=send))
    monkeypatch.setattr(notification_sources, "render", lambda envelope: {})
    allow_worker_target(monkeypatch, endpoint=endpoint)

    def leg(key):
        return wa_leg(space, member, key, endpoint=endpoint,
                      integration_generation=config.generation, integration_identity=config.integration_identity)

    def run(delivery):
        endpoint.last_inbound_at = clock.now
        endpoint.save(update_fields=["last_inbound_at"])
        worker._send(delivery.pk)
        delivery.refresh_from_db()

    return SimpleNamespace(config=config, endpoint=endpoint, clock=clock, leg=leg, run=run, send=send)


def assert_outcome(delivery, state, code, *, retryable=False):
    assert (delivery.state, delivery.last_error, delivery.retryable) == (state, code, retryable)


def assert_deadline(delivery, deadline):
    assert delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == (
        deadline.isoformat() if deadline is not None else None
    )


def assert_unknown_deadline_skip(delivery, send):
    assert_outcome(delivery, "skipped", "identity_unconfirmed")
    assert delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == UNKNOWN_PROBE_DEADLINE
    assert (delivery.claim_until, delivery.next_attempt_at) == (None, None)
    send.assert_not_called()


def transient_callback(client, harness, delivery):
    status = {
        "id": "wamid.original", "status": "failed", "recipient_id": harness.endpoint.destination[1:],
        "biz_opaque_callback_data": client_reference(harness.config, delivery), "errors": [{"code": 2}],
    }
    response = meta_post(client, webhook_document(statuses=[status]))
    assert (response.status_code, response.json().get("code")) == (200, None)
    receipt = NotificationIngress.objects.get(transport="legacy", sender_key=delivery.sender_key)
    assert (receipt.state, receipt.last_error) == ("processed", "")
    delivery.refresh_from_db()
    assert_outcome(delivery, "retrying", "unavailable", retryable=True)
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (1, "wamid.original", None)
    assert delivery.next_attempt_at is not None


def record_legacy_rejection(delivery):
    result = ProviderResult(False, error_code="rate_limited", retryable=True)
    probe = MessagingRecipientCorrelation.objects.filter(probe_notification_delivery=delivery)
    assert probe.count() == 1
    delivery = worker.record_result(delivery, result)
    assert probe.count() == 0
    return delivery


def test_r0_unresolved_ambiguous_attempt_keeps_its_error_and_is_never_resent(whatsapp_worker):
    harness = whatsapp_worker
    delivery = harness.leg("held")
    assert prepare_whatsapp(delivery) is True
    remove_deadline(delivery)
    delivery = worker.record_result(delivery,
        ProviderResult(False, error_code="provider_error", retryable=True, ambiguous=True))
    assert_outcome(delivery, "held", "provider_error")
    harness.clock.now += PROBE_WINDOW + timedelta(minutes=1)
    harness.run(delivery)

    assert_outcome(delivery, "held", "provider_error")
    assert (delivery.attempt_count, delivery.ambiguous_count, delivery.next_attempt_at) == (1, 1, None)
    assert WHATSAPP_PROBE_DEADLINE not in delivery.envelope.routing_snapshot
    assert MessagingRecipientCorrelation.objects.get().state == "probing"
    harness.send.assert_not_called()


def test_r1_preconfirmed_legacy_delivery_retries_after_signed_transient_callback(whatsapp_worker, client):
    harness = whatsapp_worker
    probe = harness.leg("confirmed-before-enqueue")
    assert prepare_whatsapp(probe) is True
    confirm(probe, alias="already-known")
    harness.clock.now += timedelta(minutes=1)
    delivery = harness.leg("callback-retry")
    assert prepare_whatsapp(delivery) is True
    remove_deadline(delivery)
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    harness.clock.now += PROBE_WINDOW
    transient_callback(client, harness, delivery)
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)

    assert_outcome(delivery, "accepted", "")
    assert_deadline(delivery, None)
    harness.send.assert_called_once()


def test_r2_records_earlier_probe_start_before_quiet_hours(whatsapp_worker, monkeypatch):
    harness = whatsapp_worker
    started = harness.clock.now
    probe = harness.leg("probe")
    assert prepare_whatsapp(probe) is True
    harness.clock.now += timedelta(minutes=1)
    delivery = held_back(harness.leg("waiter"))
    remove_deadline(delivery)
    quiet_end = harness.clock.now + timedelta(hours=1)
    monkeypatch.setattr(notification_personal_quiet, "until",
                        lambda envelope, channel, at: quiet_end if at < quiet_end else None)
    harness.run(delivery)

    assert_outcome(delivery, "retrying", "quiet_hours", retryable=True)
    assert delivery.next_attempt_at == quiet_end
    assert_deadline(delivery, started + PROBE_WINDOW)
    harness.send.assert_not_called()

    confirm(probe, alias="original")
    harness.clock.now = quiet_end
    harness.run(delivery)
    assert_outcome(delivery, "accepted", "")
    assert_deadline(delivery, started + PROBE_WINDOW)
    harness.send.assert_called_once()


def test_r3_waits_then_sends_through_the_barrier_before_cutoff(whatsapp_worker):
    harness = whatsapp_worker
    probe = harness.leg("probe")
    assert prepare_whatsapp(probe) is True
    deadline = probe.created_at + PROBE_WINDOW
    harness.clock.now += timedelta(minutes=1)
    delivery = held_back(harness.leg("queued-during-probe"))
    remove_deadline(delivery)

    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)
    assert_outcome(delivery, "retrying", "identity_unconfirmed", retryable=True)
    assert delivery.attempt_count == 0
    assert_deadline(delivery, deadline)
    harness.send.assert_not_called()

    confirm(probe, alias="original")
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)
    assert_outcome(delivery, "accepted", "")
    assert_deadline(delivery, deadline)
    harness.send.assert_called_once()


@pytest.mark.parametrize("evidence", ["marker", "scheduled-retry", "429-attempt", "quota-receipt"])
def test_legacy_history_without_a_retained_probe_skips(whatsapp_worker, evidence):
    harness = whatsapp_worker
    first = harness.leg("original")
    assert prepare_whatsapp(first) is True
    harness.clock.now += timedelta(hours=1)
    if evidence == "429-attempt":
        delivery = record_legacy_rejection(first)
        assert_outcome(delivery, "retrying", "rate_limited", retryable=True)
        assert delivery.attempt_count == 1
        delivery.next_attempt_at, delivery.retryable = None, False
    else:
        delivery = held_back(harness.leg("waiter"))
        assert_outcome(delivery, "retrying", "identity_unconfirmed", retryable=True)
        assert delivery.attempt_count == 0
        delivery.retryable = False
        if evidence != "marker":
            delivery.last_error = ""
        if evidence != "scheduled-retry":
            delivery.next_attempt_at = None
        if evidence == "quota-receipt":
            delivery.quota_reserved_at = harness.clock.now
        record_legacy_rejection(first)
    delivery.save(update_fields=["last_error", "next_attempt_at", "retryable", "quota_reserved_at"])
    remove_deadline(delivery)
    assert not MessagingRecipientCorrelation.objects.exists()
    if delivery.next_attempt_at is not None:
        harness.clock.now = delivery.next_attempt_at
    assert harness.clock.now < first.created_at + PROBE_WINDOW
    harness.run(delivery)

    assert_unknown_deadline_skip(delivery, harness.send)
    assert not MessagingRecipientCorrelation.objects.exists()


@pytest.mark.parametrize("delay,wait_error", [
    pytest.param(timedelta(minutes=1), "", id="fresh"),
    pytest.param(PROBE_WINDOW + timedelta(hours=1), "", id="worker-outage"),
    pytest.param(PROBE_WINDOW + timedelta(hours=1), "identity_unconfirmed", id="aged-waiter"),
])
@pytest.mark.parametrize("expired_probe", [False, True], ids=["no-probe", "pre-expired-probe"])
def test_legacy_delivery_without_a_live_probe_requires_no_wait_evidence(
    whatsapp_worker, monkeypatch, delay, wait_error, expired_probe,
):
    harness = whatsapp_worker
    if expired_probe:
        original = harness.leg("expired-probe")
        assert prepare_whatsapp(original) is True
        harness.clock.now += PROBE_WINDOW + timedelta(minutes=1)
    delivery = harness.leg("fresh")
    delivery.attempt_count = 0
    delivery.last_error = wait_error
    delivery.save(update_fields=["attempt_count", "last_error"])
    assert_outcome(delivery, "retrying", wait_error)
    assert delivery.next_attempt_at is None
    assert WHATSAPP_PROBE_DEADLINE not in delivery.envelope.routing_snapshot
    original_probe = MessagingRecipientCorrelation.objects.first()
    if expired_probe:
        assert (original_probe.state, original_probe.probe_notification_delivery_id) == ("probing", original.pk)
        assert original_probe.probe_started_at + PROBE_WINDOW < delivery.created_at
    else:
        assert original_probe is None

    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(provider, "_ready", lambda: True)
    monkeypatch.setattr(provider, "_live_target", lambda endpoint: True)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    monkeypatch.setattr(notification_wa_meta_http, "credentials",
                        lambda config: {"phone_number_id": "123", "access_token": "secret"})

    def graph_request(method, url, *, json, **kwargs):
        probe = MessagingRecipientCorrelation.objects.get()
        assert (probe.state, probe.probe_notification_delivery_id, probe.probe_started_at) == (
            "probing", delivery.pk, harness.clock.now,
        )
        assert (method, json["type"]) == ("POST", "text")
        assert url.endswith("/123/messages")
        return Mock(status_code=200, json=lambda: {"messages": [{"id": "wamid.new"}]})

    request = Mock(side_effect=graph_request)
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)
    harness.clock.now += delay
    harness.run(delivery)

    if wait_error:
        assert_unknown_deadline_skip(delivery, request)
        assert delivery.attempt_count == 0
        assert MessagingRecipientCorrelation.objects.first() == original_probe
        if expired_probe:
            original_probe.refresh_from_db()
            assert original_probe.probe_notification_delivery_id == original.pk
        return
    assert_outcome(delivery, "accepted", "")
    assert (delivery.attempt_count, delivery.provider_id) == (1, "wamid.new")
    assert_deadline(delivery, harness.clock.now + PROBE_WINDOW)
    harness.run(delivery)
    request.assert_called_once()


@pytest.mark.parametrize("quiet_wakeup", [False, True], ids=["untouched", "quiet-hours-only"])
def test_delivery_queued_during_an_active_probe_can_send_after_outage(whatsapp_worker, quiet_wakeup):
    harness = whatsapp_worker
    original = harness.leg("original-probe")
    assert prepare_whatsapp(original) is True
    probe = MessagingRecipientCorrelation.objects.get()
    harness.clock.now += timedelta(minutes=1)
    delivery = harness.leg("queued-during-active-probe")
    assert probe.probe_started_at < delivery.created_at < probe.probe_started_at + PROBE_WINDOW
    delivery.attempt_count = 0
    if quiet_wakeup:
        delivery.last_error = "quiet_hours"
        delivery.next_attempt_at = harness.clock.now + timedelta(hours=1)
    delivery.save(update_fields=["attempt_count", "last_error", "next_attempt_at"])
    assert_outcome(delivery, "retrying", "quiet_hours" if quiet_wakeup else "")
    assert WHATSAPP_PROBE_DEADLINE not in delivery.envelope.routing_snapshot

    harness.clock.now += PROBE_WINDOW + timedelta(hours=1)
    harness.run(delivery)

    probe.refresh_from_db()
    assert (probe.state, probe.probe_notification_delivery_id, probe.probe_started_at) == (
        "probing", delivery.pk, harness.clock.now,
    )
    assert_outcome(delivery, "accepted", "")
    assert (delivery.attempt_count, delivery.provider_id) == (1, "wamid.new")
    assert_deadline(delivery, probe.probe_started_at + PROBE_WINDOW)
    harness.run(delivery)
    harness.send.assert_called_once()


def test_aged_unattempted_delivery_waits_on_a_newly_claimed_probe(whatsapp_worker):
    harness = whatsapp_worker
    delivery = harness.leg("aged-delivery")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    harness.clock.now += PROBE_WINDOW + timedelta(hours=1)
    probe = harness.leg("probe-claimed-first")
    assert prepare_whatsapp(probe) is True
    deadline = harness.clock.now + PROBE_WINDOW

    harness.run(delivery)
    assert_outcome(delivery, "retrying", "identity_unconfirmed", retryable=True)
    assert delivery.attempt_count == 0
    assert_deadline(delivery, deadline)
    harness.send.assert_not_called()

    confirm(probe, alias="known")
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)
    assert_outcome(delivery, "accepted", "")
    assert_deadline(delivery, deadline)
    harness.send.assert_called_once()


@pytest.mark.parametrize("attempts,retryable,has_wakeup,admitted", [
    pytest.param(0, False, True, True, id="quiet-hours-only"),
    pytest.param(0, True, True, False, id="quiet-hours-overwrote-probe-wait"),
    pytest.param(1, False, True, False, id="prior-attempt"),
    pytest.param(0, False, False, False, id="quiet-hours-marker-without-wakeup"),
])
def test_legacy_quiet_hours_distinguish_a_wakeup_from_wait_history(
    whatsapp_worker, attempts, retryable, has_wakeup, admitted,
):
    harness = whatsapp_worker
    delivery = harness.leg("quiet-hours")
    delivery.attempt_count = attempts
    delivery.retryable = retryable
    delivery.last_error = "quiet_hours"
    harness.clock.now += timedelta(minutes=30)
    delivery.next_attempt_at = harness.clock.now if has_wakeup else None
    delivery.save(update_fields=["attempt_count", "retryable", "last_error", "next_attempt_at"])
    assert WHATSAPP_PROBE_DEADLINE not in delivery.envelope.routing_snapshot
    assert not MessagingRecipientCorrelation.objects.exists()

    harness.run(delivery)

    if admitted:
        assert_outcome(delivery, "accepted", "")
        assert_deadline(delivery, harness.clock.now + PROBE_WINDOW)
        probe = MessagingRecipientCorrelation.objects.get()
        assert (probe.state, probe.probe_notification_delivery_id, probe.probe_started_at) == (
            "probing", delivery.pk, harness.clock.now,
        )
        harness.send.assert_called_once()
    else:
        assert_unknown_deadline_skip(delivery, harness.send)
        assert not MessagingRecipientCorrelation.objects.exists()


@pytest.mark.parametrize("replace_probe", [False, True], ids=["claim-new-probe", "replace-expired-probe"])
def test_preconfirmed_delivery_gets_a_probe_cutoff_after_reconsent(whatsapp_worker, space, member, replace_probe):
    harness = whatsapp_worker
    original = harness.leg("original-confirmation")
    assert prepare_whatsapp(original) is True
    confirm(original, phone=original.recipient_phone_hash)
    assert MessagingRecipientCorrelation.objects.get().state == "confirmed"

    harness.clock.now += timedelta(minutes=1)
    delivery = harness.leg("preconfirmed")
    assert prepare_whatsapp(delivery) is True
    delivery.refresh_from_db()
    assert_deadline(delivery, None)

    stop()
    assert MessagingRecipientCorrelation.objects.get().state == "blocked"
    grant_consent(user=member, makerspace_id=space.pk, channel="whatsapp", action="opted_in")
    assert not MessagingRecipientCorrelation.objects.exists()
    if replace_probe:
        intervening = harness.leg("intervening-probe")
        assert prepare_whatsapp(intervening) is True
        harness.clock.now += PROBE_WINDOW + timedelta(minutes=1)

    def rate_limited(row, rendered):
        probe = MessagingRecipientCorrelation.objects.get()
        assert (probe.state, probe.probe_notification_delivery_id, probe.probe_started_at) == (
            "probing", delivery.pk, harness.clock.now,
        )
        assert_deadline(row, probe.probe_started_at + PROBE_WINDOW)
        return ProviderResult(False, error_code="rate_limited", retryable=True)

    harness.send.side_effect = rate_limited
    claimed_at = harness.clock.now
    harness.run(delivery)
    assert_outcome(delivery, "retrying", "rate_limited", retryable=True)
    assert_deadline(delivery, claimed_at + PROBE_WINDOW)
    assert not MessagingRecipientCorrelation.objects.exists()
    harness.send.assert_called_once()
    harness.send.reset_mock()

    harness.clock.now = claimed_at + PROBE_WINDOW + timedelta(minutes=1)
    assert delivery.next_attempt_at < harness.clock.now
    harness.run(delivery)
    assert_outcome(delivery, "skipped", "identity_unconfirmed")
    assert_deadline(delivery, claimed_at + PROBE_WINDOW)
    assert (delivery.claim_until, delivery.next_attempt_at) == (None, None)
    harness.send.assert_not_called()


@pytest.mark.parametrize("exit_reason", ["identity_unconfirmed", "quota_exceeded"])
def test_unsubmitted_retry_probe_is_released_after_reconsent(whatsapp_worker, space, member, client, monkeypatch, exit_reason):
    harness = whatsapp_worker
    delivery = harness.leg("retry-after-reconsent")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    cutoff = delivery.created_at + PROBE_WINDOW
    assert_deadline(delivery, cutoff)

    stop()
    assert MessagingRecipientCorrelation.objects.get().state == "blocked"
    grant_consent(user=member, makerspace_id=space.pk, channel="whatsapp", action="opted_in")
    assert not MessagingRecipientCorrelation.objects.exists()

    def reserve_retry(row):
        probe = MessagingRecipientCorrelation.objects.get()
        assert (probe.state, probe.probe_notification_delivery_id) == ("probing", delivery.pk)
        if exit_reason == "quota_exceeded":
            return False
        harness.clock.now = cutoff
        return True

    quota = Mock(side_effect=reserve_retry)
    monkeypatch.setattr(notification_quotas, "reserve", quota)
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)

    quota.assert_called_once()
    harness.send.assert_not_called()
    assert_outcome(delivery, "skipped" if exit_reason == "identity_unconfirmed" else "failed", exit_reason)
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (1, "wamid.original", None)
    assert not MessagingRecipientCorrelation.objects.exists()
    fresh = harness.leg("fresh-probe-after-retry")
    assert prepare_whatsapp(fresh) is True
    probe = MessagingRecipientCorrelation.objects.get()
    assert (probe.state, probe.probe_notification_delivery_id) == ("probing", fresh.pk)


@pytest.mark.parametrize("document", [False, True], ids=["text", "document"])
@pytest.mark.parametrize("dispatched", [False, True], ids=["local-refusal", "provider-rejection"])
def test_same_whatsapp_error_has_distinct_attempt_and_probe_outcomes(
    whatsapp_worker, space, member, client, monkeypatch, document, dispatched,
):
    harness = whatsapp_worker
    delivery = harness.leg("retry-same-error")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    stop()
    grant_consent(user=member, makerspace_id=space.pk, channel="whatsapp", action="opted_in")
    assert not MessagingRecipientCorrelation.objects.exists()
    if document:
        attach_pdf(monkeypatch)

    def graph_request(method, url, **kwargs):
        assert method == "POST"
        if url.endswith("/media"):
            return Mock(status_code=200, json=lambda: {"id": "700"})
        assert url.endswith("/messages")
        return Mock(status_code=400, headers={}, json=lambda: {"error": {"code": 131026}})

    request = Mock(side_effect=graph_request)
    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(provider, "_ready", lambda: True)
    # A rejected document's text fallback is also refused locally.
    requests_before_fallback = 2 if document else 1
    monkeypatch.setattr(provider, "_live_target", lambda endpoint: dispatched and request.call_count < requests_before_fallback)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    monkeypatch.setattr(notification_projection, "whatsapp_template_context", lambda envelope: {})
    monkeypatch.setattr(notification_projection, "whatsapp_text", lambda envelope: "Ready for pickup")
    monkeypatch.setattr(notification_wa_meta_http, "credentials", lambda config: {"phone_number_id": "123", "access_token": "secret"})
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)
    monkeypatch.setattr(notification_quotas, "reserve", lambda row: True)
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)

    assert_outcome(delivery, "failed", "invalid_endpoint")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (
        (2, "", None) if dispatched else (1, "wamid.original", None)
    )
    assert [call.args[1].rsplit("/", 1)[1] for call in request.call_args_list] == (
        (["media", "messages"] if document else ["messages"]) if dispatched else []
    )
    # Local refusal releases the unsubmitted probe; a definitive provider rejection releases it too.
    assert not MessagingRecipientCorrelation.objects.exists()


def test_legacy_provider_id_replay_cannot_reattach_after_newer_result_without_id(whatsapp_worker, client):
    harness = whatsapp_worker
    delivery = harness.leg("legacy-provider-reference")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    harness.send.return_value = ProviderResult(False, error_code="rate_limited", retryable=True)
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)
    assert_outcome(delivery, "retrying", "rate_limited", retryable=True)
    assert (delivery.attempt_count, delivery.provider_id) == (2, "")

    # No opaque client reference: this callback can only match the permanent provider ID reference.
    timestamp = int(harness.clock.now.timestamp())
    status = {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:], "timestamp": str(timestamp)}
    response = meta_post(client, webhook_document(statuses=[{**status, "status": "sent"}]))
    assert (response.status_code, response.json().get("code")) == (200, None)
    receipt = NotificationIngress.objects.filter(transport="legacy", sender_key=delivery.sender_key).latest("pk")
    assert (receipt.state, receipt.last_error) == ("processed", "")
    delivery.refresh_from_db()
    assert_outcome(delivery, "retrying", "rate_limited", retryable=True)
    assert (delivery.attempt_count, delivery.provider_id, delivery.read_at) == (2, "", None)
    assert delivery.sent_at is None
    response = meta_post(client, webhook_document(statuses=[{**status, "status": "read"}]))
    assert (response.status_code, response.json().get("code")) == (200, None)
    receipt = NotificationIngress.objects.filter(transport="legacy", sender_key=delivery.sender_key).latest("pk")
    assert (receipt.state, receipt.last_error) == ("processed", "")
    delivery.refresh_from_db()
    assert_outcome(delivery, "read", "rate_limited")
    assert (delivery.attempt_count, delivery.provider_id, delivery.next_attempt_at) == (2, "", None)
    assert int(delivery.read_at.timestamp()) == timestamp
    reference = NotificationProviderReference.objects.get(sender_key=delivery.sender_key, provider_id="wamid.original")
    assert (reference.delivery_reference, reference.attempt, reference.ambiguous) == (delivery.pk, 1, False)


def test_replacement_owner_cannot_retry_after_original_cutoff(whatsapp_worker, client):
    harness = whatsapp_worker
    first = harness.leg("original")
    assert prepare_whatsapp(first) is True
    cutoff = first.created_at + PROBE_WINDOW
    harness.clock.now += timedelta(hours=71)
    delivery = held_back(harness.leg("waiter-becomes-replacement"))
    assert_outcome(delivery, "retrying", "identity_unconfirmed", retryable=True)
    assert delivery.attempt_count == 0
    first = record_legacy_rejection(first)
    assert_outcome(first, "retrying", "rate_limited", retryable=True)
    assert not MessagingRecipientCorrelation.objects.exists()

    # Recreate the old worker's replacement attempt, which kept no cutoff.
    harness.clock.now = delivery.next_attempt_at
    pending = worker.claim(delivery.pk)
    assert pending is not None
    pending.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = None
    pending.envelope.save(update_fields=["routing_snapshot"])
    assert prepare_whatsapp(pending) is True
    assert delivery.created_at < MessagingRecipientCorrelation.objects.get(
        probe_notification_delivery=delivery,
    ).probe_started_at < cutoff
    remove_deadline(delivery)
    worker.record_result(pending, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    probe = MessagingRecipientCorrelation.objects.get(probe_notification_delivery=delivery)
    assert (probe.state, probe.confirmed_at) == ("confirmed", harness.clock.now)

    harness.clock.now = cutoff + timedelta(minutes=1)
    assert delivery.next_attempt_at < cutoff < harness.clock.now < delivery.created_at + PROBE_WINDOW
    harness.run(delivery)

    assert_unknown_deadline_skip(delivery, harness.send)


def test_finding_1_second_wait_cannot_extend_deleted_probe_cutoff(whatsapp_worker):
    harness = whatsapp_worker
    first = harness.leg("original")
    assert prepare_whatsapp(first) is True
    harness.clock.now += timedelta(hours=71)
    delivery = held_back(harness.leg("twice-deferred"))
    deadline = first.created_at + PROBE_WINDOW
    harness.clock.now = delivery.next_attempt_at
    record_legacy_rejection(first)
    assert not MessagingRecipientCorrelation.objects.exists()

    harness.clock.now = deadline
    replacement = harness.leg("replacement")
    assert prepare_whatsapp(replacement) is True
    # Recreate the second wait under probe B with the legacy unbounded snapshot.
    delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = None
    delivery.envelope.save(update_fields=["routing_snapshot"])
    pending = worker.claim(delivery.pk)
    assert pending is not None
    delivery = held_back(pending)
    assert_outcome(delivery, "retrying", "identity_unconfirmed", retryable=True)
    remove_deadline(delivery)
    confirm(replacement, alias="replacement")
    harness.clock.now = delivery.next_attempt_at
    assert deadline < harness.clock.now < delivery.created_at + PROBE_WINDOW
    harness.run(delivery)

    assert_unknown_deadline_skip(delivery, harness.send)


@pytest.mark.parametrize("error", ["rate_limited", "provider_error"])
@pytest.mark.parametrize("history", ["before-cutoff", "at-cutoff", "lost-probe-after-cutoff"])
def test_finding_2_rejections_need_a_known_live_cutoff(whatsapp_worker, monkeypatch, error, history):
    harness = whatsapp_worker
    first = harness.leg("original")
    assert prepare_whatsapp(first) is True
    harness.clock.now += timedelta(hours=71)
    delivery = held_back(harness.leg("former-waiter"))
    deadline = first.created_at + PROBE_WINDOW
    harness.clock.now = delivery.next_attempt_at
    record_legacy_rejection(first)
    assert not MessagingRecipientCorrelation.objects.exists()
    replacement = harness.leg("replacement")
    assert prepare_whatsapp(replacement) is True
    confirm(replacement, alias="replacement")

    pending = worker.claim(delivery.pk)
    assert pending is not None
    if history == "lost-probe-after-cutoff":
        # Recreate the original worker's unrestricted first attempt under probe B.
        pending.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = None
        pending.envelope.save(update_fields=["routing_snapshot"])
    assert prepare_whatsapp(pending) is True
    if error == "provider_error":
        # The old adapter recorded a successful media upload with no ID as provider_error.
        pending.envelope.source_kind = "payments.document"
        pending.envelope.save(update_fields=["source_kind"])
        monkeypatch.setattr(notification_document_dispatch, "attachment_references", lambda envelope: ())
        assert reserve(pending) is True
    result = (replace(notification_wa_meta_http.error_result(429, {}), dispatched=True) if error == "rate_limited"
              else ProviderResult(False, error_code=error, retryable=True))
    delivery = worker.record_result(pending, result)
    assert_outcome(delivery, "retrying", error, retryable=True)
    assert delivery.attempt_count == 1

    if history == "lost-probe-after-cutoff":
        remove_deadline(delivery)
        harness.clock.now = deadline + timedelta(minutes=1)
        assert delivery.next_attempt_at < deadline < harness.clock.now < delivery.created_at + PROBE_WINDOW
        harness.run(delivery)
        assert_unknown_deadline_skip(delivery, harness.send)
        return

    harness.clock.now = deadline if history == "at-cutoff" else delivery.next_attempt_at
    harness.run(delivery)
    assert_deadline(delivery, deadline)
    if history == "at-cutoff":
        assert_outcome(delivery, "skipped", "identity_unconfirmed")
        harness.send.assert_not_called()
    else:
        assert_outcome(delivery, "accepted", "")
        harness.send.assert_called_once()


def test_r0_signed_transient_callback_resolves_hold_and_allows_retry(whatsapp_worker, client):
    harness = whatsapp_worker
    delivery = harness.leg("ambiguous-probe")
    assert prepare_whatsapp(delivery) is True
    remove_deadline(delivery)
    delivery = worker.record_result(delivery,
        ProviderResult(False, error_code="timeout", retryable=True, ambiguous=True))
    assert_outcome(delivery, "held", "timeout")
    harness.clock.now += timedelta(minutes=1)
    transient_callback(client, harness, delivery)
    assert delivery.ambiguous_count == 1
    assert MessagingRecipientCorrelation.objects.get().confirmed_at == harness.clock.now
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)

    assert_outcome(delivery, "accepted", "")
    assert_deadline(delivery, delivery.created_at + PROBE_WINDOW)
    harness.send.assert_called_once()


def test_legacy_own_probe_confirmed_after_enqueue_window_has_unknown_cutoff(whatsapp_worker, client):
    harness = whatsapp_worker
    delivery = harness.leg("late-own-probe")
    deadline = delivery.created_at + PROBE_WINDOW
    harness.clock.now += timedelta(minutes=5)
    assert prepare_whatsapp(delivery) is True
    remove_deadline(delivery)
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))

    # Confirmation arrives after the enqueue window but within the probe's own window.
    harness.clock.now = deadline + timedelta(minutes=1)
    transient_callback(client, harness, delivery)
    probe = MessagingRecipientCorrelation.objects.get()
    assert deadline < probe.confirmed_at < probe.probe_started_at + PROBE_WINDOW
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)

    assert_unknown_deadline_skip(delivery, harness.send)


def attach_pdf(monkeypatch):
    monkeypatch.setattr(notification_document_dispatch, "attachment_references", lambda envelope: (object(),))
    monkeypatch.setattr(notification_document_dispatch, "attachment_source_boundary", lambda *a, **kw: nullcontext())
    monkeypatch.setattr(notification_document_dispatch, "render_attachment",
                        lambda *a, **kw: ("receipt.pdf", b"%PDF-1.7", None))


@pytest.mark.parametrize("cutoff_during,expected_requests,expected_state,expected_error", [
    (None, ["media", "messages"], "accepted", ""),
    ("upload-credentials", [], "skipped", "identity_unconfirmed"),
    ("before-dispatch", [], "skipped", "identity_unconfirmed"),
    ("successful-upload", ["media"], "skipped", "identity_unconfirmed"),
    ("rate-limited-upload", ["media"], "retrying", "rate_limited"),
    ("message-credentials", ["media"], "skipped", "identity_unconfirmed"),
    ("document-rejection", ["media", "messages"], "failed", "template_required"),
    ("fallback-preparation", ["media", "messages"], "failed", "template_required"),
])
def test_meta_document_checks_cutoff_at_each_request(
    whatsapp_worker, monkeypatch, cutoff_during, expected_requests, expected_state, expected_error,
):
    harness = whatsapp_worker
    probe = harness.leg("probe")
    assert prepare_whatsapp(probe) is True
    deadline = probe.created_at + PROBE_WINDOW
    delivery = held_back(harness.leg("document-waiter"))
    delivery.envelope.source_kind = "payments.document"
    delivery.envelope.save(update_fields=["source_kind"])
    remove_deadline(delivery)
    harness.clock.now = deadline - timedelta(seconds=1)
    confirm(probe, alias="original")

    attach_pdf(monkeypatch)
    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(provider, "_live_target", lambda endpoint: True)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)

    def ready_for_fallback():
        if cutoff_during == "fallback-preparation":
            harness.clock.now = deadline
        return True

    monkeypatch.setattr(provider, "_ready", ready_for_fallback)
    fallback = Mock(wraps=provider.send)
    monkeypatch.setattr(provider, "send", fallback)

    def credentials(config):
        stage = "message-credentials" if request.called else "upload-credentials"
        if cutoff_during == stage:
            harness.clock.now = deadline
        return {"phone_number_id": "123", "access_token": "secret"}

    def graph_request(method, url, *, json, files, **kwargs):
        assert method == "POST"
        if url.endswith("/123/media"):
            assert files == {"file": ("receipt.pdf", b"%PDF-1.7", "application/pdf")}
            if cutoff_during == "rate-limited-upload":
                harness.clock.now = deadline
                return Mock(status_code=429, headers={}, json=lambda: {})
            if cutoff_during == "successful-upload":
                harness.clock.now = deadline
            return Mock(status_code=200, json=lambda: {"id": "700"})
        assert url.endswith("/123/messages")
        assert json["type"] == "document"
        if cutoff_during == "document-rejection":
            harness.clock.now = deadline
        if cutoff_during in {"document-rejection", "fallback-preparation"}:
            return Mock(status_code=400, headers={}, json=lambda: {"error": {"code": 132001}})
        return Mock(status_code=200, json=lambda: {"messages": [{"id": "wamid.document"}]})

    request = Mock(side_effect=graph_request)
    monkeypatch.setattr(notification_wa_meta_http, "credentials", credentials)
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)
    if cutoff_during == "before-dispatch":
        class GraphSettings:
            @property
            def WHATSAPP_META_GRAPH_VERSION(self):
                harness.clock.now = deadline
                return "v25.0"

        monkeypatch.setattr(notification_wa_meta_http, "settings", GraphSettings())
    harness.run(delivery)

    assert_deadline(delivery, deadline)
    assert [call.args[1].rsplit("/", 1)[1] for call in request.call_args_list] == expected_requests
    assert_outcome(delivery, expected_state, expected_error, retryable=expected_state == "retrying")
    if cutoff_during == "fallback-preparation":
        fallback.assert_called_once()
    else:
        fallback.assert_not_called()


@pytest.mark.parametrize("document", [False, True], ids=["text", "document"])
@pytest.mark.parametrize("first_page", [True, False], ids=["before-first-get", "before-next-get"])
def test_meta_template_pagination_checks_cutoff(whatsapp_worker, monkeypatch, document, first_page):
    harness = whatsapp_worker
    probe = harness.leg("probe")
    assert prepare_whatsapp(probe) is True
    deadline = probe.created_at + PROBE_WINDOW
    delivery = held_back(harness.leg("template-waiter"))
    harness.clock.now = deadline - timedelta(seconds=1)
    confirm(probe, alias="original")
    if document:
        delivery.envelope.source_kind = "payments.document"
        delivery.envelope.save(update_fields=["source_kind"])
        attach_pdf(monkeypatch)
    else:
        WhatsAppTemplate.objects.create(configuration=harness.config, event=delivery.envelope.event,
            audience=delivery.envelope.audience, template_name="approved_text", approved=True)
    assert harness.endpoint.last_inbound_at is None

    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(provider, "_ready", lambda: True)
    monkeypatch.setattr(provider, "_live_target", lambda endpoint: True)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    load_credentials = notification_wa_meta_http.credentials

    def credentials(config):
        values = load_credentials(config)
        if first_page:
            harness.clock.now = deadline
        return values

    def page():
        harness.clock.now = deadline
        return {"data": [], "paging": {"next": "next", "cursors": {"after": "page-two"}}}

    request = Mock(return_value=Mock(status_code=200, json=page))
    monkeypatch.setattr(notification_wa_meta_http, "credentials", credentials)
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)
    worker._send(delivery.pk)
    delivery.refresh_from_db()

    assert_outcome(delivery, "skipped", "identity_unconfirmed")
    assert_deadline(delivery, deadline)
    if first_page:
        request.assert_not_called()
    else:
        request.assert_called_once()
        method, request_url = request.call_args.args
        url = urlsplit(request_url)
        assert method == "GET"
        assert url.path.endswith("/456/message_templates")
        assert "after" not in parse_qs(url.query)
        assert "after" not in request.call_args.kwargs["params"]


@pytest.mark.parametrize("preparation", ["build-opener", "https-request"])
def test_twilio_checks_cutoff_after_request_preparation(space, member, monkeypatch, settings, preparation):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    config = whatsapp_channel(space, provider="twilio", integration_identity="twilio-whatsapp", credentials={
        "account_sid": "AC" + "a" * 32, "auth_token": "b" * 32,
        "whatsapp_sender": "+14155550100", "public_base_url": "https://api.example.test",
    })
    endpoint = verified_endpoint(member, config)
    now = timezone.now()
    deadline = now + timedelta(seconds=1)
    endpoint.last_inbound_at = now
    endpoint.save(update_fields=["last_inbound_at"])
    monkeypatch.setattr(timezone, "now", lambda: now)
    intent = envelope(space, member, key="twilio-cutoff", source_kind="migration.history")
    intent.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = deadline.isoformat()
    intent.save(update_fields=["routing_snapshot"])
    delivery = NotificationDelivery.objects.create(makerspace=space, envelope=intent, channel="whatsapp",
        target_key="whatsapp", endpoint=endpoint, provider="twilio", sender_key=config.sender_key,
        recipient_phone_hash=recipient_hash("phone", member.phone_e164),
        integration_generation=endpoint.integration_generation, integration_identity=endpoint.integration_identity)
    allow_worker_target(monkeypatch, endpoint=endpoint)
    monkeypatch.setattr(notification_resolution, "eligible", lambda envelope: True)
    monkeypatch.setattr(notification_resolution, "target_eligible", lambda *args: True)
    monkeypatch.setattr(notification_sources, "render", lambda envelope: {})
    provider = TwilioWhatsAppProvider(config)
    monkeypatch.setattr(provider, "active", lambda: True)
    monkeypatch.setattr(provider, "valid_endpoint", lambda *args: True)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    if preparation == "build-opener":
        opener = Mock()
        transport = opener.open

        def prepare_at_cutoff(*args):
            nonlocal now
            now = deadline
            return opener

        prepare = Mock(side_effect=prepare_at_cutoff)
        monkeypatch.setattr(notification_wa_twilio_http.request, "build_opener", prepare)
    else:
        handler = notification_wa_twilio_http.request.HTTPSHandler
        https_request = handler.https_request
        transport = Mock()
        monkeypatch.setattr(handler, "do_open", transport)

        def preprocess_at_cutoff(self, req):
            nonlocal now
            req = https_request(self, req)
            now = deadline
            return req

        prepare = Mock(side_effect=preprocess_at_cutoff)
        monkeypatch.setattr(handler, "https_request", lambda self, req: prepare(self, req))
    worker._send(delivery.pk)
    delivery.refresh_from_db()

    assert_outcome(delivery, "skipped", "identity_unconfirmed")
    assert_deadline(delivery, deadline)
    prepare.assert_called_once()
    transport.assert_not_called()


@pytest.mark.parametrize("dispatched", [False, True], ids=["local-refusal", "provider-rejection"])
def test_twilio_http_sets_dispatch_independently_of_error_code(monkeypatch, dispatched):
    credentials = SimpleNamespace(account_sid="AC" + "a" * 32, username="user", password="secret")
    opener = Mock()
    opener.open.side_effect = HTTPError("https://api.twilio.com", 400, "Rejected", {}, BytesIO(b'{}'))
    build_opener = Mock(return_value=opener, side_effect=None if dispatched else ValueError("Local refusal"))
    monkeypatch.setattr(notification_wa_twilio_http.request, "build_opener", build_opener)

    result = notification_wa_twilio_http.send_message(credentials, {"Body": "Ready for pickup"})

    assert (result.accepted, result.error_code, result.dispatched) == (False, "provider_error", dispatched)
    assert opener.open.call_count == int(dispatched)


@pytest.mark.parametrize("upload", [
    {}, {"id": 123}, {"id": "private-media-value"}, ["private-media-value"], None,
    ValueError("private-media-value"),
])
def test_meta_missing_media_id_has_distinct_persisted_result(whatsapp_worker, monkeypatch, caplog, upload):
    harness = whatsapp_worker
    harness.endpoint.last_inbound_at = harness.clock.now
    harness.endpoint.save(update_fields=["last_inbound_at"])
    body = Mock(side_effect=upload) if isinstance(upload, ValueError) else Mock(return_value=upload)
    request = Mock(return_value=Mock(status_code=200, json=body))
    monkeypatch.setattr(notification_wa_meta_http, "credentials",
                        lambda config: {"phone_number_id": "123", "access_token": "secret"})
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)
    delivery = harness.leg("media-id")
    assert prepare_whatsapp(delivery) is True
    delivery.envelope.refresh_from_db(fields=["routing_snapshot"])
    adapter = SimpleNamespace(configuration=harness.config, _live_target=lambda endpoint: True)
    with caplog.at_level(logging.WARNING, logger=notification_wa_meta_http.__name__):
        result = meta_document(adapter, delivery, filename="receipt.pdf", pdf_bytes=b"%PDF-1.7", caption="")
    saved = worker.record_result(delivery, result)

    assert_outcome(saved, "retrying", "invalid_media_id", retryable=True)
    assert saved.provider_id == ""
    assert not MessagingRecipientCorrelation.objects.exists()
    request.assert_called_once()
    method, url = request.call_args.args
    assert method == "POST"
    assert url.endswith("/123/media")
    record, = [record for record in caplog.records if record.name == notification_wa_meta_http.__name__]
    assert (record.levelno, record.getMessage(), record.configuration_id, record.generation,
            record.channel, record.operation, record.error_code, record.retryable) == (
        logging.WARNING, "notification.meta_request_failed", harness.config.pk, harness.config.generation,
        "whatsapp", "request", "invalid_media_id", True,
    )
    assert record.exc_info is None
    assert "private-media-value" not in caplog.text


def test_worker_rechecks_cutoff_after_quota_reservation(whatsapp_worker, monkeypatch):
    harness = whatsapp_worker
    probe = harness.leg("probe")
    assert prepare_whatsapp(probe) is True
    deadline = probe.created_at + PROBE_WINDOW
    delivery = held_back(harness.leg("waiter"))
    remove_deadline(delivery)
    harness.clock.now = deadline - timedelta(seconds=1)
    confirm(probe, alias="original")

    def reserve_at_cutoff(row):
        assert reserve(row) is True
        harness.clock.now = deadline
        return True

    monkeypatch.setattr(notification_quotas, "reserve", reserve_at_cutoff)
    harness.run(delivery)

    assert_outcome(delivery, "skipped", "identity_unconfirmed")
    assert_deadline(delivery, deadline)
    harness.send.assert_not_called()


def test_legacy_signed_read_recovers_an_outgoing_meta_retry(whatsapp_worker, client, monkeypatch):
    harness = whatsapp_worker
    delivery = harness.leg("legacy-retry-crash")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    harness.clock.now = delivery.next_attempt_at

    class WorkerStopped(BaseException):
        pass

    acceptance = ProviderResult(True, provider_id="wamid.recovered")
    harness.send.return_value = acceptance

    def stop_before_saving(row, result):
        assert result == acceptance
        raise WorkerStopped

    with monkeypatch.context() as patch:
        patch.setattr(worker, "record_result", stop_before_saving)
        with pytest.raises(WorkerStopped):
            harness.run(delivery)
    harness.send.assert_called_once()
    outgoing = harness.send.call_args.args[0]
    assert outgoing.attempt_count == 2
    harness.clock.now = outgoing.claim_until + timedelta(seconds=1)
    assert worker.claim(delivery.pk) is None
    delivery.refresh_from_db()
    assert_outcome(delivery, "held", "unknown_provider_outcome")

    response = meta_post(client, webhook_document(statuses=[{
        "id": acceptance.provider_id, "status": "read", "recipient_id": harness.endpoint.destination[1:],
        "biz_opaque_callback_data": client_reference(harness.config, outgoing),
        "timestamp": str(int(harness.clock.now.timestamp())),
    }]))
    assert (response.status_code, response.json().get("code")) == (200, None)
    delivery.refresh_from_db()
    assert_outcome(delivery, "read", "unknown_provider_outcome")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (2, acceptance.provider_id, None)
    assert list(NotificationIngress.objects.filter(transport="legacy", sender_key=delivery.sender_key)
                .order_by("pk").values_list("state", "last_error")) == [("processed", ""), ("processed", "")]


@pytest.mark.parametrize("error", ["document_render_failed", "unavailable"])
def test_confirmed_meta_retry_exhausts_preparation_budget(whatsapp_worker, client, monkeypatch, error):
    harness = whatsapp_worker
    delivery = harness.leg("retry-render-failures")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    assert MessagingRecipientCorrelation.objects.get().state == "confirmed"
    intent = delivery.envelope
    intent.routing_snapshot[WHATSAPP_PROBE_DEADLINE] = None
    intent.save(update_fields=["routing_snapshot"])

    if error == "document_render_failed":
        attach_pdf(monkeypatch)
        attempt = Mock(side_effect=notification_document_dispatch.DocumentDeliveryError(error))
        monkeypatch.setattr(notification_document_dispatch, "render_attachment", attempt)
    else:
        # A timed-out media upload is uncertain, but no WhatsApp message was dispatched.
        attempt = Mock(return_value=ProviderResult(False, error_code=error, retryable=True,
                                                   ambiguous=True, dispatched=False))
        monkeypatch.setattr(notification_document_dispatch, "send_document", attempt)

    for failures in range(1, ENVELOPE_DELIVERY_MAX_ATTEMPTS + 1):
        harness.clock.now = delivery.next_attempt_at
        harness.run(delivery)
        retryable = failures < ENVELOPE_DELIVERY_MAX_ATTEMPTS
        assert_outcome(delivery, "retrying" if retryable else "failed", error, retryable=retryable)
        assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (1, "wamid.original", None)
        assert (delivery.next_attempt_at is not None) == retryable
    harness.clock.now += timedelta(hours=1)
    harness.run(delivery)
    assert_outcome(delivery, "failed", error)
    assert attempt.call_count == ENVELOPE_DELIVERY_MAX_ATTEMPTS
    harness.send.assert_not_called()


def test_definitive_rejection_resolves_the_matching_sweep_held_probe(whatsapp_worker):
    harness = whatsapp_worker
    delivery = harness.leg("sweep-held-probe")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    rejection = replace(notification_wa_meta_http.error_result(429, {}), dispatched=True)
    assert (rejection.dispatched, rejection.accepted, rejection.ambiguous, rejection.provider_id,
            rejection.error_code, rejection.retryable) == (True, False, False, "", "rate_limited", True)

    def reject_after_sweep(outgoing, rendered):
        harness.clock.now = outgoing.claim_until + timedelta(seconds=1)
        assert worker.claim(delivery.pk) is None
        delivery.refresh_from_db()
        assert_outcome(delivery, "held", "unknown_provider_outcome")
        stale_claim = copy(outgoing)
        stale_claim.claim_until -= timedelta(seconds=1)
        stale_result = worker.record_result(stale_claim, rejection)
        assert_outcome(stale_result, "held", "unknown_provider_outcome")
        probe = MessagingRecipientCorrelation.objects.get()
        assert (probe.state, probe.probe_notification_delivery_id) == ("probing", delivery.pk)
        return rejection

    harness.send.side_effect = reject_after_sweep
    harness.run(delivery)

    harness.send.assert_called_once()
    assert_outcome(delivery, "retrying", "rate_limited", retryable=True)
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (1, "", None)
    assert not MessagingRecipientCorrelation.objects.exists()
    fresh = harness.leg("probe-after-sweep-rejection")
    assert prepare_whatsapp(fresh) is True
    probe = MessagingRecipientCorrelation.objects.get()
    assert (probe.state, probe.probe_notification_delivery_id) == ("probing", fresh.pk)


def test_rejection_cleanup_cannot_delete_reconsented_probe(whatsapp_worker, space, member, monkeypatch):
    harness = whatsapp_worker
    delivery = harness.leg("probe-replaced-after-stop")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    old_savepoint_depth = len(connection.savepoint_ids)
    deferred_releases = []

    def defer_cleanup(current, *, reservation=None):
        old_probe = MessagingRecipientCorrelation.objects.get()
        assert reservation == (old_probe.pk, old_probe.probe_started_at)
        assert len(connection.savepoint_ids) > old_savepoint_depth
        current.refresh_from_db()
        assert_outcome(current, "retrying", "rate_limited", retryable=True)
        current.probe_reservation = reservation
        deferred_releases.append((current, old_probe))

    harness.send.return_value = ProviderResult(False, error_code="rate_limited", retryable=True)
    with monkeypatch.context() as patch:
        patch.setattr(correlation, "release_canonical_probe", defer_cleanup)
        harness.run(delivery)

    # Each operation enters its own lock boundary after result processing exits.
    (current, old_probe), = deferred_releases
    harness.clock.now = current.next_attempt_at
    stop()
    old_probe.refresh_from_db()
    assert old_probe.state == "blocked"
    grant_consent(user=member, makerspace_id=space.pk, channel="whatsapp", action="opted_in")
    assert not MessagingRecipientCorrelation.objects.exists()
    replacement = worker.claim(current.pk)
    assert replacement.attempt_count == current.attempt_count + 1
    assert worker.prepare_claimed_whatsapp(replacement) is True
    new_probe = MessagingRecipientCorrelation.objects.get()
    assert (new_probe.state, new_probe.probe_notification_delivery_id) == ("probing", current.pk)
    assert new_probe.pk != old_probe.pk
    worker.release_unsubmitted_probe(current)

    probe = MessagingRecipientCorrelation.objects.get()
    assert (probe.pk, probe.state, probe.probe_notification_delivery_id) == (new_probe.pk, "probing", delivery.pk)
    waiting = held_back(harness.leg("waits-behind-reconsented-probe"))
    assert_outcome(waiting, "retrying", "identity_unconfirmed", retryable=True)
