import io
import json
import logging
from types import SimpleNamespace
from urllib.error import HTTPError, URLError

import pytest

from apps.audit.models import AuditLog
from apps.hardware_requests.models import HardwareRequest
from apps.hardware_requests.notifications_p2_requests import request_revision
from apps.integrations.models_contract import NotificationDelivery
from apps.integrations.models_destinations import NotificationDestination
from apps.integrations.models_endpoints import NotificationEndpoint
from apps.integrations.models_notifications import NotificationPreference
from apps.integrations.notification_delivery import record_result
from apps.integrations.notification_outbox import emit
from apps.integrations.notification_providers import ProviderResult, provider_for
from apps.integrations.notification_telegram_transport import call
from apps.integrations.telegram import send_message

pytestmark = pytest.mark.django_db


@pytest.fixture
def linked(telegram_account, begin, webhook):
    _, code, _ = begin()
    assert webhook(code).status_code == 200
    endpoint = NotificationEndpoint.objects.get()
    c = telegram_account
    c.space.enabled_modules = sorted(set(c.space.enabled_modules) | {"notifications", "request_workflow", "staff_admin"})
    c.space.enabled_features = sorted(set(c.space.enabled_features) | {"loans.enabled"})
    c.space.save(update_fields=["enabled_modules", "enabled_features"])
    NotificationPreference.objects.update_or_create(
        makerspace=c.space, feature="hardware_requests", channel="telegram", defaults={"enabled": True},
    )
    row = HardwareRequest.objects.create(
        makerspace=c.space, requester=c.user, requester_username=c.user.username,
        requester_contact_email=c.user.email, status=HardwareRequest.Status.PENDING_APPROVAL,
    )
    # Decisions 1184/817: emit snapshots the proved endpoint and supplies a live, refreshable envelope.
    envelope = emit(
        makerspace=c.space, recipient=c.user, feature="hardware_requests", stream="hardware",
        event="submitted", audience="requester", dedup_key=f"telegram-delivery:{row.pk}",
        source_kind="hardware.request", source_id=row.pk, revision=request_revision(row), subject=row,
    )
    delivery = NotificationDelivery.objects.create(
        makerspace=c.space, envelope=envelope, endpoint=endpoint, channel="telegram", provider="telegram",
        target_key=f"endpoint:{endpoint.pk}", integration_generation=endpoint.integration_generation,
        integration_identity=endpoint.integration_identity, attempt_count=1,
    )
    return SimpleNamespace(account=c, endpoint=endpoint, delivery=delivery, provider=provider_for(c.config))


def test_dm_is_plain_text_without_keyboards(linked, bot_http):
    bot_http.responses.append({"ok": True, "result": {"message_id": 12}})
    result = linked.provider.send(linked.delivery, {"text": "<b>Borrowed</b> *tool*", "html": "<b>secret</b>",
        "reply_markup": {"inline_keyboard": [[{"callback_data": "accept:1"}]]}, "parse_mode": "HTML"})
    assert result == ProviderResult(True, provider_id="12")
    request, timeout = bot_http.calls[-1]
    assert request.full_url == "https://telegram.invalid/bot12345:private-token/sendMessage"
    assert timeout == 5
    assert json.loads(request.data) == {"chat_id": "789", "text": "<b>Borrowed</b> *tool*"}


def test_dm_trims_to_telegram_limit(linked, bot_http):
    bot_http.responses.append({"ok": True, "result": {"message_id": 13}})
    result = linked.provider.send(linked.delivery, {"text": "a" * 10000})
    assert result == ProviderResult(True, provider_id="13")
    payload = json.loads(bot_http.calls[-1][0].data)
    assert payload == {"chat_id": "789", "text": "a" * 4095 + "…"}


@pytest.mark.parametrize("http_status", [True, False])
def test_rate_limit_preserves_retry_after_without_revoking(linked, bot_http, http_status):
    data = {"ok": False, "error_code": 429, "parameters": {"retry_after": 123}, "description": "private-token 789"}
    bot_http.responses.append(HTTPError("https://telegram.invalid", 429, "rate", {}, io.BytesIO(json.dumps(data).encode()))
                              if http_status else data)
    result = linked.provider.send(linked.delivery, {"text": "private body"})
    assert result == ProviderResult(
        False, retryable=True, error_code="rate_limited", sanitized_error="rate_limited", retry_after=123,
    )
    linked.endpoint.refresh_from_db()
    assert linked.endpoint.revoked_at is None
    assert "private-token" not in str(result) and "private body" not in str(result)


@pytest.mark.parametrize("delay,expected", [(999999, 3600), (-100, 1), ("abc", None), (True, None)])
def test_retry_after_is_bounded(linked, bot_http, delay, expected):
    bot_http.responses.append({"ok": False, "error_code": 429, "parameters": {"retry_after": delay}})
    result = linked.provider.send(linked.delivery, {"text": "body"})
    assert result == ProviderResult(
        False, retryable=True, error_code="rate_limited", sanitized_error="rate_limited", retry_after=expected,
    )


@pytest.mark.parametrize("http_status", [True, False])
def test_blocked_bot_revokes_endpoint_once(linked, bot_http, http_status):
    data = {"ok": False, "error_code": 403, "description": "bot was blocked by the user"}
    bot_http.responses.append(HTTPError("https://telegram.invalid", 403, "forbidden", {}, io.BytesIO(json.dumps(data).encode()))
                              if http_status else data)
    result = linked.provider.send(linked.delivery, {"text": "body"})
    assert result == ProviderResult(False, error_code="invalid_endpoint", sanitized_error="invalid_endpoint")
    linked.endpoint.refresh_from_db()
    assert linked.endpoint.revoked_at and linked.endpoint.verification_state == "revoked"
    assert AuditLog.objects.filter(action="notification.endpoint_revoked").count() == 1
    count = len(bot_http.calls)
    assert linked.provider.send(linked.delivery, {"text": "body"}) == ProviderResult(
        False, error_code="invalid_endpoint",
    )
    assert len(bot_http.calls) == count
    assert AuditLog.objects.filter(action="notification.endpoint_revoked").count() == 1


@pytest.mark.parametrize("error,code", [
    (TimeoutError("private-token"), "timeout"),
    (URLError(TimeoutError("private-token")), "timeout"),
    (URLError("private-token"), "unavailable"),
])
def test_transport_failures_are_safe_and_typed(linked, bot_http, caplog, error, code):
    bot_http.responses.append(error)
    with caplog.at_level(logging.DEBUG):
        result = linked.provider.send(linked.delivery, {"text": "private body"})
    # Decision 817: transport failure during a POST leaves acceptance uncertain.
    assert result == ProviderResult(False, retryable=True, error_code=code, sanitized_error=code, ambiguous=True)
    assert "private-token" not in caplog.text and "private body" not in caplog.text
    assert "private-token" not in str(result)
    recorded = record_result(linked.delivery, result)
    assert recorded.state == "held"
    assert recorded.last_error == code
    assert recorded.retryable is False
    assert recorded.next_attempt_at is None


@pytest.mark.parametrize("response,code", [
    ({"ok": False, "error_code": 500}, "unavailable"),
    ([], "timeout"),
    ({"ok": True, "result": None}, "timeout"),
])
def test_bad_upstream_response_never_crashes(linked, bot_http, response, code):
    bot_http.responses.append(response)
    result = linked.provider.send(linked.delivery, {"text": "body"})
    assert result == ProviderResult(False, retryable=True, error_code=code, sanitized_error=code, ambiguous=True)


def test_missing_message_id_is_ambiguous(linked, bot_http):
    bot_http.responses.append({"ok": True, "result": {}})
    result = linked.provider.send(linked.delivery, {"text": "body"})
    assert result == ProviderResult(
        False, retryable=True, error_code="timeout", sanitized_error="timeout", ambiguous=True,
    )


def test_room_provider_wraps_existing_transport(telegram_account, monkeypatch):
    from apps.integrations.models import NotificationDeliveryLog
    c = telegram_account
    room = NotificationDestination.objects.create(makerspace=c.space, channel="telegram", label="Staff", telegram_chat_id="-100")
    calls = []
    monkeypatch.setattr("apps.integrations.telegram.send_message", lambda *args, **kwargs: calls.append((args, kwargs)) or True)
    assert provider_for(c.config).test(room) == ProviderResult(True)
    assert calls == [((c.space, "Space Works test alert."), {"destination": room})]
    log = NotificationDeliveryLog.objects.create(makerspace=c.space, channel="telegram", destination=room,
        destination_label=room.label, feature="hardware_requests", event="submitted", text_body="Staff summary")
    assert provider_for(c.config).send(log, {"text": log.text_body}) == ProviderResult(True)
    assert calls[-1] == ((c.space, "Staff summary"), {"destination": room})
    log.destination = None
    assert provider_for(c.config).send(log, {"text": log.text_body}) == ProviderResult(
        False, error_code="invalid_endpoint",
    )
    assert len(calls) == 2


def test_room_payload_and_legacy_fallback_unchanged(telegram_account, bot_http):
    c = telegram_account
    c.config.set_credentials({})
    c.config.save(update_fields=["credentials"])
    c.space.set_telegram_bot_token("legacy-token")
    c.space.telegram_group_chat_id = "-123"
    c.space.save(update_fields=["telegram_bot_token", "telegram_group_chat_id"])
    bot_http.responses.append({"ok": True, "result": {"message_id": 1}})
    assert send_message(c.space, "room alert") is True
    req, _ = bot_http.calls[-1]
    assert req.full_url == "https://telegram.invalid/botlegacy-token/sendMessage"
    assert json.loads(req.data) == {"chat_id": "-123", "text": "room alert"}


def test_contract_token_is_shared_with_room_delivery(telegram_account, bot_http):
    c = telegram_account
    c.space.telegram_group_chat_id = "-123"
    bot_http.responses.append({"ok": True, "result": {"message_id": 1}})
    assert send_message(c.space, "room alert") is True
    assert bot_http.calls[-1][0].full_url == "https://telegram.invalid/bot12345:private-token/sendMessage"


@pytest.mark.parametrize("audience", ["requester", "staff", "member"])
def test_personal_body_cannot_fall_through_to_a_room(linked, bot_http, audience):
    linked.delivery.endpoint_id = None
    linked.delivery.envelope.audience = audience
    before = len(bot_http.calls)
    result = linked.provider.send(linked.delivery, {"text": "requester private body"})
    assert result == ProviderResult(False, error_code="invalid_endpoint")
    assert len(bot_http.calls) == before


def test_getme_timeout_is_not_an_ambiguous_send(bot_http):
    bot_http.responses.append(TimeoutError("private-token"))
    result, data = call("12345:private-token", "getMe", {})
    assert result == ProviderResult(False, retryable=True, error_code="timeout", sanitized_error="timeout")
    assert data is None


@pytest.mark.parametrize("extra", [{"reply_markup": {"inline_keyboard": []}}, {"parse_mode": "HTML"}])
def test_transport_rejects_keyboard_or_parse_mode_even_from_internal_callers(telegram_environment, extra):
    result, _ = call("12345:private-token", "sendMessage", {"chat_id": "789", "text": "body", **extra})
    assert result == ProviderResult(False, error_code="provider_error", sanitized_error="provider_error")
    telegram_environment.assert_not_called()
