import json
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

import pytest

from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.notifications_p2_requests import request_revision
from apps.integrations import notification_mattermost_http, notification_slack_http
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.models_notifications import NotificationPreference
from apps.integrations.notification_delivery import record_result
from apps.integrations.notification_discord import DiscordProvider
from apps.integrations.notification_mattermost import MattermostProvider
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_providers import ProviderResult
from apps.integrations.notification_slack import SlackProvider

PROVIDERS = {"slack": SlackProvider, "mattermost": MattermostProvider, "discord": DiscordProvider}
MESSAGE = "Private body"
PRIVATE_ERROR = ("private-bot-token", "https://chat.example/private", MESSAGE, "U123")
pytestmark = pytest.mark.django_db


@pytest.fixture
def personal_delivery(chat, channel):
    c = chat(channel)
    c.space.enabled_modules = sorted(set(c.space.enabled_modules) | {"request_workflow", "staff_admin"})
    c.space.enabled_features = sorted(set(c.space.enabled_features) | {"loans.enabled"})
    c.space.save(update_fields=["enabled_modules", "enabled_features"])
    row = HardwareRequest.objects.create(
        makerspace=c.space, requester=c.user, requester_username=c.user.username,
        requester_contact_email=c.user.email, status=HardwareRequest.Status.PENDING_APPROVAL,
    )
    NotificationPreference.objects.create(
        makerspace=c.space, feature="hardware_requests", channel=channel, enabled=True,
    )
    envelope = emit(
        makerspace=c.space, recipient=c.user, feature="hardware_requests", stream="hardware",
        event="submitted", audience="requester", dedup_key=f"chat-delivery:{row.pk}",
        source_kind="hardware.request", source_id=row.pk, revision=request_revision(row), subject=row,
    )
    return NotificationDelivery.objects.create(
        makerspace=c.space, envelope=envelope, channel=channel, endpoint=c.endpoint,
        target_key=f"endpoint:{c.endpoint.pk}", provider=channel,
        integration_generation=c.endpoint.integration_generation,
        integration_identity=c.endpoint.integration_identity,
    )


def http_response(status, payload, *, retry_after=None):
    response = Mock(status=status)
    response.read.return_value = json.dumps(payload).encode()
    response.getheader.return_value = retry_after
    return response


@pytest.fixture
def chat_http(monkeypatch):
    def target(url):
        parts = urlsplit(url)
        return SimpleNamespace(url=url, host_header=parts.netloc, request_target=parts.path, addresses=("pinned",))

    resolve_fixed = Mock(side_effect=target)
    resolve_mattermost = Mock(side_effect=lambda base, path: target(base + path))
    connection = Mock()
    connect = Mock(return_value=connection)
    monkeypatch.setattr(notification_slack_http, "resolve_webhook_target", resolve_fixed)
    monkeypatch.setattr(notification_mattermost_http, "resolve_server", resolve_mattermost)
    monkeypatch.setattr(notification_slack_http, "_PinnedHTTPSConnection", connect)
    return SimpleNamespace(
        connection=connection, connect=connect, resolvers=(resolve_fixed, resolve_mattermost),
    )


@pytest.fixture
def dm_exchange(channel, personal_delivery):
    user = personal_delivery.endpoint.destination
    identity_suffix = f"{personal_delivery.endpoint.configuration_id}:{personal_delivery.pk}"
    if channel == "slack":
        return SimpleNamespace(
            setup=[
                ("POST", "/api/auth.test", None, {"ok": True, "team_id": "T123"}),
                ("POST", "/api/conversations.open", {"users": user}, {"ok": True, "channel": {"id": "D123"}}),
            ],
            send_path="/api/chat.postMessage",
            sent={"ok": True, "ts": "123.456"},
            provider_id="123.456",
            payload={
                "channel": "D123", "text": MESSAGE,
                "client_msg_id": str(uuid5(NAMESPACE_URL, f"spaceworks:slack:{identity_suffix}")),
                "unfurl_links": False, "unfurl_media": False,
            },
        )
    if channel == "mattermost":
        bot = "b" * 26
        return SimpleNamespace(
            setup=[
                ("GET", "/api/v4/users/me", None, {"id": bot, "is_bot": True}),
                ("GET", f"/api/v4/users/{user}", None, {"id": user}),
                ("POST", "/api/v4/channels/direct", [bot, user], {"id": "channel"}),
            ],
            send_path="/api/v4/posts",
            sent={"id": "message"},
            provider_id="message",
            payload={
                "channel_id": "channel", "message": MESSAGE,
                "pending_post_id": uuid5(NAMESPACE_URL, f"spaceworks:mm:{identity_suffix}").hex,
            },
        )
    return SimpleNamespace(
        setup=[("POST", "/api/v10/users/@me/channels", {"recipient_id": user}, {"id": "111"})],
        send_path="/api/v10/channels/111/messages",
        sent={"id": "message"},
        provider_id="message",
        payload={"content": MESSAGE, "allowed_mentions": {"parse": []},
                 "nonce": str(personal_delivery.pk), "enforce_nonce": True},
    )


@pytest.mark.parametrize("channel", PROVIDERS)
def test_personal_delivery_opens_dm_then_sends_with_stable_identity(personal_delivery, channel, chat_http, dm_exchange):
    connection = chat_http.connection
    connection.getresponse.side_effect = [
        *(http_response(200, payload) for _, _, _, payload in dm_exchange.setup),
        http_response(200, dm_exchange.sent),
    ] * 2
    provider = PROVIDERS[channel](personal_delivery.endpoint.configuration)
    for _ in range(2):
        assert provider.send(personal_delivery, {"text": MESSAGE}) == ProviderResult(
            True, provider_id=dm_exchange.provider_id,
        )
    calls = [
        (*request.args, json.loads(request.kwargs["body"]) if request.kwargs["body"] else None)
        for request in connection.request.call_args_list
    ]
    expected = [(method, path, body) for method, path, body, _ in dm_exchange.setup]
    assert calls == (expected + [("POST", dm_exchange.send_path, dm_exchange.payload)]) * 2


@pytest.mark.parametrize("channel", PROVIDERS)
@pytest.mark.parametrize("code,retryable", [("invalid_endpoint", False), ("rate_limited", True), ("timeout", True)])
def test_delivery_errors_are_sanitized_and_preserve_retry_metadata(
    personal_delivery, channel, code, retryable, chat_http, dm_exchange, caplog,
):
    private_error = " ".join(PRIVATE_ERROR)
    failure = {
        "invalid_endpoint": http_response(403, {"error": private_error}),
        "rate_limited": http_response(429, {"error": private_error}, retry_after="17"),
        "timeout": TimeoutError(private_error),
    }[code]
    connection = chat_http.connection
    connection.getresponse.side_effect = [
        *(http_response(200, payload) for _, _, _, payload in dm_exchange.setup),
        failure,
    ]
    provider = PROVIDERS[channel](personal_delivery.endpoint.configuration)
    result = provider.send(personal_delivery, {"text": MESSAGE})
    assert result == ProviderResult(
        False, error_code=code, sanitized_error=code, retryable=retryable,
        retry_after=17 if code == "rate_limited" else None, ambiguous=code == "timeout",
    )
    assert connection.request.call_args.args == ("POST", dm_exchange.send_path)
    assert all(value not in result.sanitized_error and value not in caplog.text for value in PRIVATE_ERROR)
    if code == "timeout":
        record_result(personal_delivery, result)
        personal_delivery.refresh_from_db()
        assert personal_delivery.state == "held"
        assert personal_delivery.last_error == "timeout"
        assert personal_delivery.retryable is False
        assert personal_delivery.next_attempt_at is None


@pytest.mark.parametrize("channel", PROVIDERS)
def test_generation_rotation_invalidates_endpoint_before_network(personal_delivery, channel, chat_http):
    config = personal_delivery.endpoint.configuration
    provider = PROVIDERS[channel](config)
    type(config).objects.filter(pk=config.pk).update(generation=config.generation + 1)
    result = provider.send(personal_delivery, {"text": MESSAGE})
    assert result == ProviderResult(False, error_code="invalid_endpoint", sanitized_error="invalid_endpoint")
    for resolve in chat_http.resolvers:
        resolve.assert_not_called()
    chat_http.connect.assert_not_called()


@pytest.mark.parametrize("channel", PROVIDERS)
@pytest.mark.parametrize("destination", [False, True])
def test_room_provider_preserves_legacy_webhook_call(chat, channel, destination, monkeypatch):
    c = chat(channel)
    room = SimpleNamespace(makerspace_id=c.space.pk, channel=channel, is_active=True) if destination else None
    fake = Mock(return_value=True)
    monkeypatch.setattr("apps.integrations.webhooks.send_webhook", fake)
    result = PROVIDERS[channel](c.config).send_room("Staff summary", room)
    assert result.accepted
    fake.assert_called_once_with(c.space, channel=channel, text="Staff summary", destination=room)


@pytest.mark.parametrize("channel", PROVIDERS)
def test_room_disabled_refuses_without_falling_back(chat, channel):
    c = chat(channel)
    c.config.room_enabled = False
    c.config.save(update_fields=["room_enabled"])
    assert not PROVIDERS[channel](c.config).send_room("private").accepted


@pytest.mark.parametrize("channel", PROVIDERS)
def test_unexpected_provider_failure_has_no_private_logging(personal_delivery, channel, chat_http, caplog):
    chat_http.connection.getresponse.side_effect = RuntimeError(" ".join(PRIVATE_ERROR))
    provider = PROVIDERS[channel](personal_delivery.endpoint.configuration)
    result = provider.send(personal_delivery, {"text": MESSAGE})
    assert result == ProviderResult(False, error_code="provider_error", ambiguous=True)
    chat_http.connection.getresponse.assert_called_once_with()
    assert all(value not in result.sanitized_error and value not in caplog.text for value in PRIVATE_ERROR)
