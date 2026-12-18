import hashlib
import hmac
import json
from copy import copy
from datetime import timedelta
from inspect import unwrap
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock, call
from urllib.error import HTTPError

import pytest
from apps.integrations.constants import ENVELOPE_DELIVERY_MAX_ATTEMPTS
from apps.integrations.messaging import correlation
from apps.integrations.messaging.consent import grant_consent
from apps.integrations.messaging.legacy_probe import (
    PROBE_WINDOW,
    WHATSAPP_FRESH_CLAIM,
    WHATSAPP_PROBE_DEADLINE,
)
from apps.integrations.messaging.protections import unmapped_alias_suppressions
from apps.integrations.messaging.webhook_payloads import alias_hash
from apps.integrations.models_cutover import (
    NotificationIngress,
    NotificationProviderReference,
)
from apps.integrations.notification_addressed import prepare_whatsapp
from apps.integrations.notification_attachment_sources import DocumentDeliveryError
from apps.integrations.notification_delivery_claim import (
    WHATSAPP_HELD_CLAIM,
    WHATSAPP_OUTGOING_ATTEMPT,
    WHATSAPP_PREPARATION_FAILURES,
)
from apps.integrations.notification_providers import ProviderResult
from apps.integrations.notification_wa_callback_apply import WHATSAPP_FALLBACK_PENDING, _enqueue_fallback
from apps.integrations.notification_wa_meta import MetaWhatsAppProvider
from apps.integrations.notification_wa_meta_reference import client_reference
from django.db import OperationalError
from django.urls import reverse
from django.utils import timezone

from apps.integrations import (
    document_email_state,
    notification_document_dispatch,
    notification_outbox,
    notification_projection,
    notification_quotas,
    notification_tasks,
    notification_wa_meta_http,
    notification_wa_twilio_http,
)
from apps.integrations import notification_delivery as worker
from apps.integrations.models import MessagingRecipientCorrelation
from tests.messaging import test_whatsapp_legacy_decision
from tests.messaging.test_barrier_m1h_b import stop, wa_leg
from tests.messaging.test_webhooks_m1h_b import meta_document, meta_post
from tests.messaging.test_whatsapp_legacy_decision import (
    assert_outcome,
    attach_pdf,
    transient_callback,
)

pytestmark = pytest.mark.django_db
whatsapp_worker = test_whatsapp_legacy_decision.whatsapp_worker


def post_status(client, harness, status, route):
    payload = meta_document(statuses=[status])
    if route == "legacy":
        response = meta_post(client, payload)
        assert (response.status_code, response.json().get("code")) == (200, None)
        return
    payload["object"] = "whatsapp_business_account"
    payload["entry"][0]["changes"][0]["value"]["messaging_product"] = "whatsapp"
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(b"meta-secret", body, hashlib.sha256).hexdigest()
    path = reverse("whatsapp-meta-webhook", kwargs={"makerspace_id": harness.config.makerspace_id,
        "generation": harness.config.generation, "phone_number_id": "123"})
    response = client.post(path, body, content_type="application/json", HTTP_X_HUB_SIGNATURE_256=signature)
    assert (response.status_code, response.json()) == (200, {"accepted": True})


def captured_fallback(callbacks):
    """Find the fallback independently of operational alert callbacks."""
    callback, = [callback for callback in callbacks if getattr(unwrap(callback), "func", None) is _enqueue_fallback]
    return callback


def test_fresh_claim_survives_failed_post_lease_lookup(whatsapp_worker, monkeypatch):
    harness = whatsapp_worker
    delivery = harness.leg("fresh-lease-lookup-failure")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    canonical_envelopes = correlation._canonical_envelopes
    lookups = []

    def lookup(row):
        lookups.append(row.claim_until is not None)
        if lookups == [False, True]:
            raise OperationalError("post-lease snapshot lookup failed")
        return canonical_envelopes(row)

    monkeypatch.setattr(correlation, "_canonical_envelopes", lookup)
    harness.run(delivery)

    assert lookups == [False, True]
    assert_outcome(delivery, "retrying", "provider_error", retryable=True)
    assert (delivery.attempt_count, delivery.claim_until) == (0, None)
    assert delivery.next_attempt_at > harness.clock.now
    delivery.envelope.refresh_from_db()
    assert delivery.envelope.routing_snapshot[WHATSAPP_FRESH_CLAIM] is True
    assert WHATSAPP_PROBE_DEADLINE not in delivery.envelope.routing_snapshot
    assert not MessagingRecipientCorrelation.objects.exists()
    harness.send.assert_not_called()

    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)

    harness.send.assert_called_once()
    assert_outcome(delivery, "accepted", "")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (1, "wamid.new", None)
    delivery.envelope.refresh_from_db()
    assert delivery.envelope.routing_snapshot[WHATSAPP_PROBE_DEADLINE] == (harness.clock.now + PROBE_WINDOW).isoformat()
    assert WHATSAPP_FRESH_CLAIM not in delivery.envelope.routing_snapshot


@pytest.mark.parametrize("recovery", ["commit", "sweep"])
def test_terminal_document_callback_reserves_email_after_commit(
    whatsapp_worker, client, monkeypatch, django_capture_on_commit_callbacks, recovery,
):
    harness = whatsapp_worker
    delivery = harness.leg("document-callback-lock-order")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    intent = delivery.envelope
    intent.source_kind, intent.event, intent.processed_at = "payments.document", "document_issued", harness.clock.now
    intent.save(update_fields=["source_kind", "event", "processed_at"])
    monkeypatch.setattr(worker, "resolve", lambda envelope, fallback=False: [
        SimpleNamespace(channel="email", endpoint=None),
    ] if fallback else [])

    def decision(*, event, perform=None, **identity):
        assert identity["makerspace_id"] == delivery.makerspace_id
        if perform is not None:
            perform()
        return SimpleNamespace(intent=SimpleNamespace(generation=0))

    decide = Mock(side_effect=decision)
    enqueue = Mock()
    monkeypatch.setattr(document_email_state, "decide", decide)
    monkeypatch.setattr(notification_outbox, "enqueue", enqueue)

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        post_status(client, harness, {"id": "wamid.original", "status": "failed",
            "recipient_id": harness.endpoint.destination[1:], "errors": [{"code": 131026}]}, "canonical")
        # This entry point takes the document-email intent lock in production.
        decide.assert_not_called()
        enqueue.assert_not_called()
    callback = captured_fallback(callbacks)
    delivery.refresh_from_db()
    intent.refresh_from_db()
    assert_outcome(delivery, "failed", "invalid_endpoint")
    assert intent.processed_at == harness.clock.now
    assert intent.routing_snapshot[WHATSAPP_FALLBACK_PENDING] is True
    assert not intent.deliveries.filter(channel="email").exists()

    if recovery == "commit":
        callback()
        callback()
        decide.assert_called_once()
        assert decide.call_args.kwargs["event"] == "reserve"
        enqueue.assert_called_once_with(intent.pk)
    else:
        schedule = Mock()
        monkeypatch.setattr(notification_tasks.deliver_envelope, "delay", schedule)
        monkeypatch.setattr(worker, "send", Mock())
        notification_tasks.sweep_notification_outbox()
        assert schedule.call_args_list.count(call(intent.pk)) == 1
        notification_tasks.deliver_envelope(intent.pk)
        assert any(decision_call.kwargs["event"] == "reserve" for decision_call in decide.call_args_list)
        enqueue.assert_not_called()

    intent.refresh_from_db()
    assert WHATSAPP_FALLBACK_PENDING not in intent.routing_snapshot
    assert list(intent.deliveries.filter(channel="email").values_list("state", "last_error")) == [("retrying", "")]


@pytest.mark.parametrize("provider", ["twilio", "meta"])
@pytest.mark.parametrize("structured", [False, True], ids=["bare-502", "provider-502"])
def test_message_http_502_only_releases_probe_for_structured_rejection(
    space, member, settings, monkeypatch, provider, structured,
):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    delivery = wa_leg(space, member, f"{provider}-message-http-502")
    delivery.provider, delivery.attempt_count = provider, 0
    delivery.save(update_fields=["provider", "attempt_count"])
    claimed = worker.claim(delivery.pk)
    assert worker.prepare_claimed_whatsapp(claimed) is True
    assert worker.outgoing_attempt(claimed).attempt_count == 1

    if provider == "twilio":
        credentials = SimpleNamespace(account_sid="AC" + "a" * 32, username="user", password="secret")
        body = b'{"code":63009}' if structured else b"Bad Gateway"
        transport = Mock(side_effect=HTTPError("https://api.twilio.com", 502, "Bad Gateway", {}, BytesIO(body)))
        monkeypatch.setattr(notification_wa_twilio_http.request, "build_opener", lambda *args: SimpleNamespace(open=transport))
        result = notification_wa_twilio_http.send_message(credentials, {"Body": "Ready for pickup"})
        request, = transport.call_args.args
        assert (request.get_method(), request.full_url.rsplit("/", 1)[1]) == ("POST", "Messages.json")
    else:
        config = SimpleNamespace(pk=1, generation=1)
        body = Mock(return_value={"error": {"code": 2}}) if structured else Mock(side_effect=ValueError("Bad Gateway"))
        transport = Mock(return_value=SimpleNamespace(status_code=502, headers={}, json=body))
        monkeypatch.setattr(notification_wa_meta_http.requests, "request", transport)
        monkeypatch.setattr(notification_wa_meta_http, "credentials",
                            lambda config: {"phone_number_id": "123", "access_token": "secret"})
        result = notification_wa_meta_http.send_message(config, member.phone_e164,
            {"type": "text", "text": {"body": "Ready for pickup"}})
        method, url = transport.call_args.args
        assert (method, url.rsplit("/", 1)[1]) == ("POST", "messages")

    transport.assert_called_once()
    assert (result.accepted, result.error_code, result.dispatched, result.ambiguous, result.retryable) == (
        False, "unavailable", True, not structured, True,
    )
    saved = worker.record_result(claimed, result)
    assert_outcome(saved, "retrying" if structured else "held", "unavailable", retryable=structured)
    assert (saved.attempt_count, saved.provider_id, saved.claim_until, saved.ambiguous_count) == (
        1, "", None, int(not structured),
    )
    if not structured:
        assert (saved.next_attempt_at, worker.claim(delivery.pk)) == (None, None)
    assert list(MessagingRecipientCorrelation.objects.values_list("state", "probe_notification_delivery_id")) == (
        [] if structured else [("probing", delivery.pk)]
    )


@pytest.mark.parametrize("replay_route", ["canonical", "legacy"])
def test_old_transient_callback_cannot_reopen_newer_sweep_hold(whatsapp_worker, client, monkeypatch, replay_route):
    class WorkerStopped(BaseException):
        pass

    harness = whatsapp_worker
    delivery = harness.leg("cross-route-old-failure")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    prior = {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:],
        "biz_opaque_callback_data": client_reference(harness.config, delivery)}
    failure = {**prior, "status": "failed", "errors": [{"code": 131000}]}
    initial_route = "legacy" if replay_route == "canonical" else "canonical"
    post_status(client, harness, failure, initial_route)
    delivery.refresh_from_db()
    assert_outcome(delivery, "retrying", "unavailable", retryable=True)
    harness.clock.now = delivery.next_attempt_at

    def stop_before_saving(row, result):
        assert result == ProviderResult(True, provider_id="wamid.new")
        raise WorkerStopped

    with monkeypatch.context() as patch:
        patch.setattr(worker, "record_result", stop_before_saving)
        with pytest.raises(WorkerStopped):
            harness.run(delivery)
    outgoing = harness.send.call_args.args[0]
    assert outgoing.attempt_count == 2
    harness.clock.now = outgoing.claim_until + timedelta(seconds=1)
    assert worker.claim(delivery.pk) is None

    post_status(client, harness, failure, replay_route)
    delivery.refresh_from_db()
    delivery.envelope.refresh_from_db()
    assert_outcome(delivery, "held", "unknown_provider_outcome")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until, delivery.next_attempt_at) == (
        1, prior["id"], None, None,
    )
    assert delivery.envelope.routing_snapshot[WHATSAPP_OUTGOING_ATTEMPT] == {
        "attempt": 2, "claim_until": outgoing.claim_until.isoformat(),
    }
    assert worker.claim(delivery.pk) is None
    harness.run(delivery)
    harness.send.assert_called_once()

    post_status(client, harness, {**prior, "id": "wamid.new", "status": "read",
        "biz_opaque_callback_data": client_reference(harness.config, outgoing)}, replay_route)
    delivery.refresh_from_db()
    assert_outcome(delivery, "read", "unknown_provider_outcome")
    assert (delivery.attempt_count, delivery.provider_id) == (2, "wamid.new")
    assert list(NotificationIngress.objects.order_by("pk").values_list("transport", "state", "last_error")) == [
        (initial_route, "processed", ""), (replay_route, "processed", ""), (replay_route, "processed", ""),
    ]


@pytest.mark.parametrize("route", ["canonical", "legacy"])
def test_old_sent_and_failure_cannot_reopen_newer_sweep_hold(whatsapp_worker, client, route):
    harness = whatsapp_worker
    delivery = harness.leg("old-sent-before-old-failure")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    prior = {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:],
        "biz_opaque_callback_data": client_reference(harness.config, delivery)}
    harness.clock.now = delivery.next_attempt_at
    claimed = worker.claim(delivery.pk)
    outgoing = worker.outgoing_attempt(claimed)
    assert outgoing.attempt_count == 2
    harness.clock.now = claimed.claim_until + timedelta(seconds=1)
    assert worker.claim(delivery.pk) is None

    for status in [{"status": "sent"}, {"status": "failed", "errors": [{"code": 131000}]}]:
        post_status(client, harness, {**prior, **status, "timestamp": str(int(harness.clock.now.timestamp()))}, route)
        delivery.refresh_from_db()
        assert_outcome(delivery, "held", "unknown_provider_outcome")
        assert (delivery.attempt_count, delivery.provider_id, delivery.sent_at,
                delivery.claim_until, delivery.next_attempt_at) == (1, prior["id"], None, None, None)
    assert worker.claim(delivery.pk) is None
    assert list(NotificationIngress.objects.order_by("pk").values_list("transport", "state", "last_error")) == [
        ("legacy", "processed", ""), (route, "processed", ""), (route, "processed", ""),
    ]


@pytest.mark.parametrize("route", ["canonical", "legacy"])
@pytest.mark.parametrize("status", ["delivered", "read"])
def test_historical_success_settles_rejected_retry(whatsapp_worker, client, route, status):
    harness = whatsapp_worker
    delivery = harness.leg("historical-success-after-rejection")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    harness.send.return_value = ProviderResult(False, error_code="rate_limited", retryable=True)
    harness.clock.now = delivery.next_attempt_at
    harness.run(delivery)
    assert_outcome(delivery, "retrying", "rate_limited", retryable=True)
    assert (delivery.attempt_count, delivery.provider_id) == (2, "")
    harness.clock.now = delivery.next_attempt_at
    timestamp = int(harness.clock.now.timestamp())

    # No echoed token: both routes must resolve the permanent provider reference.
    post_status(client, harness, {"id": "wamid.original", "recipient_id": harness.endpoint.destination[1:],
        "status": status, "timestamp": str(timestamp)}, route)
    delivery.refresh_from_db()
    assert_outcome(delivery, status, "rate_limited")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until, delivery.next_attempt_at) == (
        2, "", None, None,
    )
    assert int(getattr(delivery, f"{status}_at").timestamp()) == timestamp
    receipt = NotificationIngress.objects.latest("pk")
    assert (receipt.state, receipt.last_error) == ("processed", "")
    harness.run(delivery)
    harness.send.assert_called_once()


@pytest.mark.parametrize("route", ["canonical", "legacy"])
def test_historical_read_stops_document_message_during_media_upload(whatsapp_worker, client, monkeypatch, route):
    harness = whatsapp_worker
    delivery = harness.leg("historical-read-during-media-upload")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    harness.clock.now = delivery.next_attempt_at
    timestamp = int(harness.clock.now.timestamp())
    attach_pdf(monkeypatch)
    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    monkeypatch.setattr(provider, "_live_target", lambda endpoint: True)

    def upload(method, url, **kwargs):
        assert method == "POST" and url.endswith("/media")
        post_status(client, harness, {"id": "wamid.original", "status": "read", "timestamp": str(timestamp),
            "recipient_id": harness.endpoint.destination[1:]}, route)
        return Mock(status_code=200, json=lambda: {"id": "700"})

    request = Mock(side_effect=upload)
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)

    harness.run(delivery)

    request.assert_called_once()
    assert_outcome(delivery, "read", "unavailable")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until, delivery.next_attempt_at) == (
        1, "wamid.original", None, None,
    )
    assert int(delivery.read_at.timestamp()) == timestamp
    receipt = NotificationIngress.objects.latest("pk")
    assert (receipt.state, receipt.last_error) == ("processed", "")


@pytest.mark.parametrize("route", ["canonical", "legacy"])
@pytest.mark.parametrize("mismatch", ["phone", "alias"])
def test_wrong_recipient_transient_failure_cannot_bind_or_clear_lease(whatsapp_worker, client, route, mismatch):
    harness = whatsapp_worker
    delivery = harness.leg("wrong-recipient-status")
    delivery.attempt_count = 0
    delivery.recipient_alias_hash = alias_hash("expected-alias")
    delivery.save(update_fields=["attempt_count", "recipient_alias_hash"])
    claimed = worker.claim(delivery.pk)
    outgoing = worker.outgoing_attempt(claimed)
    status = {"id": "wamid.forged-binding", "status": "failed", "errors": [{"code": 131000}],
        "recipient_id": harness.endpoint.destination[1:], "recipient_user_id": "expected-alias",
        "biz_opaque_callback_data": client_reference(harness.config, outgoing)}
    status.update({"recipient_id": "14155550199"} if mismatch == "phone" else {"recipient_user_id": "wrong-alias"})
    post_status(client, harness, status, route)
    delivery.refresh_from_db()
    assert_outcome(delivery, "retrying", "", retryable=claimed.retryable)
    assert (delivery.attempt_count, delivery.provider_id, delivery.recipient_alias_hash,
            delivery.claim_until, delivery.next_attempt_at, delivery.failed_at) == (
        1, "", alias_hash("expected-alias"), claimed.claim_until, None, None,
    )
    assert delivery.envelope.routing_snapshot[WHATSAPP_OUTGOING_ATTEMPT] == {
        "attempt": 1, "claim_until": claimed.claim_until.isoformat(),
    }
    assert not NotificationProviderReference.objects.filter(provider_id=status["id"]).exists()
    receipt = NotificationIngress.objects.get()
    assert (receipt.state, receipt.last_error) == ("held", "correlation_or_tenant_hold")


@pytest.mark.parametrize("exit_at, previous_failures, state, code, attempts", [
    ("quota", 0, "skipped", "identity_unconfirmed", 1),
    ("quota-before-cutoff", 0, "retrying", "provider_error", 0),
    ("quota-before-cutoff", ENVELOPE_DELIVERY_MAX_ATTEMPTS - 1, "failed", "provider_error", 0),
    ("document", 0, "skipped", "identity_unconfirmed", 1),
    ("render-error", 0, "retrying", "document_render_failed", 0),
    ("render-error", ENVELOPE_DELIVERY_MAX_ATTEMPTS - 1, "failed", "document_render_failed", 0),
])
def test_matching_undispatched_result_resolves_sweep_hold(
    whatsapp_worker, monkeypatch, exit_at, previous_failures, state, code, attempts,
):
    harness = whatsapp_worker
    delivery = harness.leg("swept-preparation")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    intent = delivery.envelope
    intent.source_kind = "payments.document"
    deadline = harness.clock.now + timedelta(minutes=6)
    intent.routing_snapshot = {WHATSAPP_PROBE_DEADLINE: deadline.isoformat(),
        WHATSAPP_PREPARATION_FAILURES: previous_failures}
    intent.save(update_fields=["source_kind", "routing_snapshot"])
    monkeypatch.setattr(worker, "resolve", lambda envelope, fallback=False: [
        SimpleNamespace(channel="email", endpoint=None) if fallback
        else SimpleNamespace(channel="whatsapp", endpoint=harness.endpoint),
    ])
    attach_pdf(monkeypatch)
    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    request = Mock(side_effect=AssertionError("The worker must not contact Meta"))
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)

    def sweep():
        delivery.refresh_from_db()
        lease = delivery.claim_until
        probe = MessagingRecipientCorrelation.objects.get()
        assert (probe.state, probe.probe_notification_delivery_id) == ("probing", delivery.pk)
        harness.clock.now = deadline if exit_at in {"quota", "document"} else lease + timedelta(seconds=1)
        assert worker.claim(delivery.pk) is None
        delivery.refresh_from_db()
        intent.refresh_from_db()
        assert_outcome(delivery, "held", "unknown_provider_outcome")
        assert intent.routing_snapshot[WHATSAPP_HELD_CLAIM] == lease.isoformat()
        assert (WHATSAPP_OUTGOING_ATTEMPT in intent.routing_snapshot) == (not exit_at.startswith("quota"))

    def reserve(row):
        if exit_at.startswith("quota"):
            sweep()
        return True

    def render_attachment(*args, **kwargs):
        sweep()
        if exit_at == "render-error":
            raise DocumentDeliveryError("document_render_failed")
        return "receipt.pdf", b"%PDF-1.7", None

    monkeypatch.setattr(notification_quotas, "reserve", reserve)
    monkeypatch.setattr(notification_document_dispatch, "render_attachment", render_attachment)
    harness.run(delivery)

    request.assert_not_called()
    assert_outcome(delivery, state, code, retryable=state == "retrying")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (attempts, "", None)
    assert (delivery.next_attempt_at is not None) == (state == "retrying")
    intent.refresh_from_db()
    assert WHATSAPP_HELD_CLAIM not in intent.routing_snapshot
    assert WHATSAPP_OUTGOING_ATTEMPT not in intent.routing_snapshot
    assert intent.routing_snapshot[WHATSAPP_PREPARATION_FAILURES] == previous_failures + int(
        exit_at in {"render-error", "quota-before-cutoff"})
    assert not MessagingRecipientCorrelation.objects.exists()
    assert list(intent.deliveries.filter(channel="email").values_list("state", "last_error")) == (
        [] if state == "retrying" else [("retrying", "")]
    )


@pytest.mark.parametrize("stage", ["live-target", "media-upload", "message-post"])
def test_only_message_post_makes_an_unexpected_exception_ambiguous(whatsapp_worker, monkeypatch, stage):
    harness = whatsapp_worker
    delivery = harness.leg("message-transport-boundary")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    if stage == "media-upload":
        attach_pdf(monkeypatch)
    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    monkeypatch.setattr(provider, "_ready", lambda: True)
    live_target = Mock(return_value=True, side_effect=OperationalError("live read failed") if stage == "live-target" else None)
    monkeypatch.setattr(provider, "_live_target", live_target)
    monkeypatch.setattr(notification_projection, "whatsapp_template_context", lambda envelope: {})
    monkeypatch.setattr(notification_projection, "whatsapp_text", lambda envelope: "Ready for pickup")
    request = Mock(side_effect=OperationalError("transport aborted"))
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)

    harness.run(delivery)

    dispatched = stage == "message-post"
    assert_outcome(delivery, "held" if dispatched else "retrying",
        "timeout" if dispatched else "provider_error", retryable=not dispatched)
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until, delivery.ambiguous_count) == (
        int(dispatched), "", None, int(dispatched),
    )
    assert (delivery.next_attempt_at is not None) == (not dispatched)
    assert live_target.call_count == (2 if stage == "media-upload" else 1)
    assert [call.args[1].rsplit("/", 1)[1] for call in request.call_args_list] == {
        "live-target": [], "media-upload": ["media"], "message-post": ["messages"],
    }[stage]
    assert list(MessagingRecipientCorrelation.objects.values_list("state", "probe_notification_delivery_id")) == (
        [("probing", delivery.pk)] if dispatched else []
    )
    delivery.envelope.refresh_from_db()
    assert delivery.envelope.routing_snapshot.get(WHATSAPP_PREPARATION_FAILURES, 0) == int(not dispatched)


def test_dispatched_document_rejection_survives_local_text_refusal(whatsapp_worker, monkeypatch):
    harness = whatsapp_worker
    delivery = harness.leg("document-rejection-before-text-refusal")
    delivery.attempt_count = 0
    delivery.save(update_fields=["attempt_count"])
    attach_pdf(monkeypatch)
    request = Mock(side_effect=[Mock(status_code=200, json=lambda: {"id": "700"}),
        Mock(status_code=400, headers={}, json=lambda: {"error": {"code": 132001}})])
    monkeypatch.setattr(notification_wa_meta_http.requests, "request", request)
    provider = MetaWhatsAppProvider(harness.config)
    monkeypatch.setattr(worker, "provider_for", lambda config: provider)
    monkeypatch.setattr(provider, "_ready", lambda: True)
    monkeypatch.setattr(provider, "_live_target", lambda endpoint: request.call_count < 2)
    monkeypatch.setattr(notification_projection, "whatsapp_template_context", lambda envelope: {})
    monkeypatch.setattr(notification_projection, "whatsapp_text", lambda envelope: "Ready for pickup")
    send = provider.send
    fallback_results = []

    def refuse_text(row, rendered):
        result = send(row, rendered)
        fallback_results.append((result.error_code, result.dispatched))
        return result

    fallback = Mock(side_effect=refuse_text)
    monkeypatch.setattr(provider, "send", fallback)

    harness.run(delivery)

    fallback.assert_called_once()
    assert fallback_results == [("invalid_endpoint", False)]
    assert [call.args[1].rsplit("/", 1)[1] for call in request.call_args_list] == ["media", "messages"]
    assert request.call_args.kwargs["json"]["type"] == "document"
    assert_outcome(delivery, "failed", "template_required")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until, delivery.next_attempt_at) == (
        1, "", None, None,
    )
    assert not MessagingRecipientCorrelation.objects.exists()


def test_rejected_retry_releases_probe_after_prior_phone_only_read(whatsapp_worker, space, member, client):
    harness = whatsapp_worker
    delivery = harness.leg("rejected-probe-after-prior-read")
    assert prepare_whatsapp(delivery) is True
    worker.record_result(delivery, ProviderResult(True, provider_id="wamid.original"))
    transient_callback(client, harness, delivery)
    stop("unmapped-stop")
    assert MessagingRecipientCorrelation.objects.get().state == "blocked"
    grant_consent(user=member, makerspace_id=space.pk, channel="whatsapp", action="opted_in")
    assert not MessagingRecipientCorrelation.objects.exists()
    assert unmapped_alias_suppressions(delivery.sender_key).count() == 1
    harness.clock.now = delivery.next_attempt_at
    read_at = int(harness.clock.now.timestamp())

    def reject_after_prior_read(outgoing, rendered):
        assert (outgoing.attempt_count, outgoing.provider_id) == (2, "wamid.original")
        probe = MessagingRecipientCorrelation.objects.get()
        post_status(client, harness, {"id": "wamid.original", "status": "read",
            "recipient_id": harness.endpoint.destination[1:], "timestamp": str(read_at)}, "legacy")
        delivery.refresh_from_db()
        probe.refresh_from_db()
        assert_outcome(delivery, "read", "unavailable")
        assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until) == (1, "wamid.original", None)
        assert (probe.state, probe.probe_notification_delivery_id) == ("probing", delivery.pk)
        return ProviderResult(False, error_code="rate_limited", retryable=True)

    harness.send.side_effect = reject_after_prior_read
    harness.run(delivery)

    harness.send.assert_called_once()
    assert_outcome(delivery, "read", "unavailable")
    assert (delivery.attempt_count, delivery.provider_id, delivery.claim_until, delivery.next_attempt_at) == (
        2, "", None, None,
    )
    assert int(delivery.read_at.timestamp()) == read_at
    assert not MessagingRecipientCorrelation.objects.exists()
    fresh = harness.leg("probe-after-rejected-retry")
    assert prepare_whatsapp(fresh) is True
    probe = MessagingRecipientCorrelation.objects.get()
    assert (probe.state, probe.probe_notification_delivery_id) == ("probing", fresh.pk)


@pytest.mark.parametrize("result, applied_state, released_on_match", [
    (ProviderResult(True, provider_id="wamid.new"), "accepted", False),
    (ProviderResult(False, ambiguous=True, error_code="timeout"), "held", False),
    (ProviderResult(False, error_code="not_configured"), "failed", True),
    (ProviderResult(False, retryable=True, error_code="rate_limited"), "retrying", True),
    (ProviderResult(False, error_code="identity_unconfirmed", dispatched=False), "skipped", True),
    (ProviderResult(False, retryable=True, error_code="unavailable", dispatched=False), "retrying", True),
    (ProviderResult(False, error_code="quota_exceeded", dispatched=False), "failed", True),
    (ProviderResult(False, error_code="live_eligibility_changed", dispatched=False), "skipped", True),
    (ProviderResult(False, retryable=True, ambiguous=True, error_code="unavailable"), "held", False),
    (ProviderResult(False, retryable=True, error_code="unavailable"), "retrying", True),
], ids=["accepted", "ambiguous", "dispatched-final", "dispatched-retryable",
        "undispatched-cutoff", "undispatched-retryable", "undispatched-final", "undispatched-local-skip",
        "unstructured-message-5xx", "structured-message-5xx"])
@pytest.mark.parametrize("state, error, matching", [
    ("retrying", "rate_limited", True),
    ("held", "unknown_provider_outcome", True),
    ("held", "unknown_provider_outcome", False),
    ("held", "timeout", True),
    ("read", "", True),
    ("failed", "not_configured", True),
    ("skipped", "identity_unconfirmed", True),
], ids=["active", "sweep-held", "stale-sweep-held", "other-hold", "success", "terminal-failure", "skipped"])
def test_whatsapp_result_application_table(
    space, member, settings, monkeypatch, result, applied_state, released_on_match, state, error, matching,
):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    row = wa_leg(space, member, "result-table")
    assert prepare_whatsapp(row) is True
    row.provider_id, row.claim_until = "wamid.old", now + timedelta(minutes=5)
    row.save(update_fields=["provider_id", "claim_until"])
    assert worker.outgoing_attempt(row).attempt_count == 2
    swept = (state, error) == ("held", "unknown_provider_outcome")
    if swept:
        now = row.claim_until + timedelta(seconds=1)
        assert worker.claim(row.pk) is None
    else:
        type(row).objects.filter(pk=row.pk).update(state=state, last_error=error, retryable=state == "retrying")

    claimed = copy(row)
    if not matching:
        claimed.claim_until -= timedelta(seconds=1)
    settled = worker.record_result(claimed, result)
    settled.refresh_from_db()

    applies = matching and (state in {"retrying", "skipped"} or (swept and not result.ambiguous)
                            or (state == "held" and result.accepted))
    expected_state = applied_state if applies else state
    expected_error = result.error_code if applies else error
    assert_outcome(settled, expected_state, expected_error, retryable=expected_state == "retrying")
    advances = matching and result.dispatched
    assert (settled.attempt_count, settled.provider_id) == (
        (2, result.provider_id) if advances else (1, "wamid.old")
    )
    released = released_on_match if matching else not result.dispatched
    assert list(MessagingRecipientCorrelation.objects.values_list("state", "probe_notification_delivery_id")) == (
        [] if released else [("probing", row.pk)]
    )
