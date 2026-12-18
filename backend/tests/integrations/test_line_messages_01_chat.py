
"""Pre-send failures, Telegram contents and bounded outbox recovery."""
import json
import socket
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import HTTPError, URLError

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.integrations import notification_document_dispatch, notification_slack_http, notification_tasks
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_endpoints import ChannelConfiguration, NotificationEndpoint
from apps.integrations.notification_providers import ProviderResult
from apps.integrations.notification_slack import SlackProvider, workspace_identity
from apps.integrations.notification_telegram import TelegramProvider
from apps.integrations.notification_telegram_transport import call
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.gate_runtime import tenant_write
from tests.integrations.reconciliation_helpers import account
from tests.messaging.canonical_helpers import envelope
from tests.return_helpers import make_space


def slack_sender(monkeypatch, connections):
    identity = workspace_identity("T1")
    config = SimpleNamespace(pk=1, refresh_from_db=Mock(), integration_identity=identity,
                             get_credentials=lambda: {"team_id": "T1", "bot_token": "token"})
    monkeypatch.setattr("apps.integrations.notification_slack.live_endpoint", Mock(return_value="U1"))
    target = SimpleNamespace(host_header="slack.com", request_target="/api", addresses=("v6", "v4"))
    monkeypatch.setattr(notification_slack_http, "resolve_webhook_target", Mock(return_value=target))
    factory = Mock(side_effect=connections)
    monkeypatch.setattr(notification_slack_http, "_PinnedHTTPSConnection", factory)
    return SlackProvider(config), factory


def response(status, payload):
    return Mock(status=status, read=Mock(return_value=json.dumps(payload).encode()))


def test_connect_failures_try_other_validated_addresses_without_submitting(monkeypatch):
    connections = [Mock(connect=Mock(side_effect=ConnectionRefusedError)) for _ in range(2)]
    provider, factory = slack_sender(monkeypatch, connections)
    result = notification_slack_http.failure_result("slack", lambda: provider.send_personal(object(), "Body", "1"))
    assert (result.error_code, result.retryable, result.ambiguous) == ("unavailable", True, False)
    assert [args[1] for args, _ in factory.call_args_list] == ["v6", "v4"]
    for connection in connections:
        connection.request.assert_not_called()
        connection.close.assert_called_once()


@pytest.mark.parametrize("failure_method,ambiguous", [("auth.test", False), ("chat.postMessage", True)])
def test_slack_502_is_ambiguous_only_during_publication(failure_method, ambiguous, monkeypatch):
    responses = {"auth.test": response(200, {"ok": True, "team_id": "T1"}),
                 "conversations.open": response(200, {"ok": True, "channel": {"id": "D1"}}),
                 "chat.postMessage": response(200, {"ok": True, "ts": "1"})}
    responses[failure_method] = response(502, {})
    connections = [Mock(getresponse=Mock(return_value=reply)) for reply in responses.values()]
    provider, _ = slack_sender(monkeypatch, connections)
    result = notification_slack_http.failure_result("slack", lambda: provider.send_personal(object(), "Body", "1"))
    assert (result.error_code, result.retryable, result.ambiguous) == ("unavailable", True, ambiguous)


@pytest.mark.parametrize("reason,ambiguous", [
    (socket.gaierror("DNS failed"), False),
    (ConnectionRefusedError(), False),
    (ConnectionResetError(), True),
])
def test_telegram_distinguishes_unreachable_provider_from_reset(reason, ambiguous, monkeypatch):
    monkeypatch.setattr("apps.integrations.notification_telegram_transport.request.urlopen",
                        Mock(side_effect=URLError(reason)))
    result, data = call("bot-token", "sendMessage", {"chat_id": "123", "text": "Body"})
    assert (result.error_code, result.retryable, result.ambiguous, data) == ("unavailable", True, ambiguous, None)


@pytest.mark.parametrize("rendered,expected", [({"subject": "S", "text": "T"}, "S\nT"), ({"subject": "S"}, "S")])
def test_telegram_sends_the_subject_even_without_a_body(rendered, expected, monkeypatch):
    delivery = SimpleNamespace(makerspace_id=1, endpoint_id=1, integration_generation=2,
                               integration_identity="identity", endpoint=SimpleNamespace(user_id=5),
                               envelope=SimpleNamespace(recipient_id=5))
    config = SimpleNamespace(makerspace_id=1, generation=2, integration_identity="identity")
    provider = TelegramProvider(config)
    monkeypatch.setattr(provider, "_endpoint_current", Mock(return_value=True))
    monkeypatch.setattr(provider, "_token", lambda: "bot-token")
    delivery.endpoint.destination = "123"
    send = Mock(return_value=ProviderResult(True, "1"))
    monkeypatch.setattr("apps.integrations.notification_telegram.send_text", send)
    assert provider.send(delivery, rendered).accepted
    send.assert_called_once_with("bot-token", "123", expected)


def test_telegram_document_caption_contains_the_subject(monkeypatch):
    monkeypatch.setattr(notification_document_dispatch, "render_attachment",
                        lambda *args, **kwargs: ("document.pdf", b"pdf", None))
    provider = SimpleNamespace(send_document=Mock(return_value=ProviderResult(True, "1")))
    delivery = SimpleNamespace(channel="telegram", makerspace_id=1, envelope=SimpleNamespace(recipient_id=2))
    result = notification_document_dispatch._send_attachment(provider, delivery, {"subject": "S", "text": "T"}, object())
    assert result.accepted is True
    provider.send_document.assert_called_once_with(delivery, filename="document.pdf", pdf_bytes=b"pdf", caption="S\nT")


@pytest.mark.django_db
def test_telegram_403_revokes_as_system_actor(monkeypatch):
    space, user = make_space("messages-blocked-bot"), account()
    config = ChannelConfiguration.objects.create(makerspace=space, channel="telegram", provider="telegram")
    now = timezone.now()
    with tenant_write(space.pk):
        endpoint = NotificationEndpoint.objects.create(
            makerspace=space, user=user, channel="telegram", provider="telegram", destination="123",
            provider_subject="123", identity_digest="c" * 64, configuration=config,
            integration_identity=config.integration_identity, integration_generation=config.generation,
            consented_at=now, verified_at=now, consent_version="v1",
        )
    provider = TelegramProvider(config)
    monkeypatch.setattr(provider, "_endpoint_current", Mock(return_value=True))
    monkeypatch.setattr(provider, "_token", lambda: "bot-token")
    monkeypatch.setattr("apps.integrations.notification_telegram_transport.request.urlopen",
                        Mock(side_effect=HTTPError("https://example.test", 403, "Forbidden", {}, None)))
    result = provider._dm(endpoint, "Notice")
    endpoint.refresh_from_db()
    assert (result.accepted, result.error_code, endpoint.verification_state) == (False, "invalid_endpoint", "revoked")
    assert endpoint.revoked_at is not None
    audit = AuditLog.objects.get(makerspace=space, action="notification.endpoint_revoked", target_id=str(endpoint.pk))
    assert audit.actor_id is None


def isolate_sweep(monkeypatch):
    monkeypatch.setattr("apps.integrations.operation_failure_policy.sweep", Mock())
    monkeypatch.setattr("apps.notifications.browser_firebase_delivery.sweep_pending", Mock())
    monkeypatch.setattr("apps.integrations.notification_media.cleanup_grants", Mock())
    delay = Mock()
    monkeypatch.setattr(notification_tasks.deliver_envelope, "delay", delay)
    return delay


@pytest.mark.django_db
def test_ingress_recovery_failure_does_not_skip_due_envelopes(monkeypatch):
    space, user = make_space("messages-due-while-ingress-down"), account()
    due = envelope(space, user)
    delay = isolate_sweep(monkeypatch)
    monkeypatch.setattr("apps.integrations.notification_ingress.recover", Mock(side_effect=RuntimeError))
    notification_tasks.sweep_notification_outbox()
    delay.assert_called_once_with(due.pk)


@pytest.mark.django_db
@pytest.mark.parametrize("unavailable", ["archived", "importing", "aborted"])
def test_unavailable_tenant_does_not_fill_the_sweep_window(unavailable, monkeypatch):
    inactive = make_space("messages-unservable-sweep")
    active = make_space("messages-active-sweep")
    user = account()
    older = timezone.now() - timedelta(minutes=10)
    with tenant_write(inactive.pk):
        NotificationEnvelope.objects.bulk_create([
            NotificationEnvelope(makerspace=inactive, recipient=user, feature="bookings", event="confirmed",
                audience="member", source_kind="migration.history", dedup_key=f"sweep:older:{i}", available_at=older)
            for i in range(200)
        ])
    state = {"archived_at": older} if unavailable == "archived" else {"lifecycle_state": unavailable}
    Makerspace.objects.filter(pk=inactive.pk).update(**state)
    due = envelope(active, user)
    delay = isolate_sweep(monkeypatch)
    monkeypatch.setattr("apps.integrations.notification_ingress.recover", Mock())
    notification_tasks.sweep_notification_outbox()
    delay.assert_called_once_with(due.pk)
