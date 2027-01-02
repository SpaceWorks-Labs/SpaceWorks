"""Personal transports return exact provider outcomes; ORM access is forbidden."""
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.error import URLError
from urllib.request import Request

import pytest

from apps.integrations import notification_slack_http as chat
from apps.integrations import notification_telegram_transport as telegram
from apps.integrations import notification_wa_meta_http as meta
from apps.integrations import notification_wa_twilio_http as twilio
from apps.integrations.messaging import transport
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.faults_census_D06 import FAULTS, pinned_fault, requests_fault, urllib_fault, assert_sanitized

pytestmark = [pytest.mark.area_notifications, pytest.mark.area_telegram,
              pytest.mark.area_slack, pytest.mark.area_mattermost,
              pytest.mark.area_discord, pytest.mark.area_sms, pytest.mark.area_whatsapp]


def _assert_result(result, code, retryable, ambiguous):
    assert (result.accepted, result.provider_id, result.error_code,
            result.retryable, result.ambiguous, result.retry_after) == (
                False, "", code, retryable, ambiguous, None)


def _diagnostic_gaps(faults=FAULTS):
    return list(faults)


def _assert_diagnostic(caplog, code):
    assert [record.__dict__.get("error_code") for record in caplog.records] == [code]
    assert_sanitized(caplog.records)


@pytest.mark.parametrize("site", sites_for("telegram"), ids=site_id)
@pytest.mark.parametrize("method", ("getMe", "sendMessage", "sendDocument"))
@pytest.mark.parametrize("fault", _diagnostic_gaps())
def test_telegram_transport_failure(site, method, fault, monkeypatch, caplog):
    send, reply = urllib_fault(monkeypatch, telegram.request, fault, opener=method == "sendDocument")
    payload = {} if method == "getMe" else {"chat_id": "123", "text" if method == "sendMessage" else "caption": "Test"}
    result, data = telegram.call("123:token", method, payload, filename="test.pdf", pdf_bytes=b"%PDF-1.4\n")
    # notification_telegram_transport.call: every failed SEND (sendMessage/sendDocument) may already have reached the
    # chat, so it is ambiguous (the worker then holds it instead of replaying); getMe changes nothing and never is.
    # A 200 whose body is not a Bot API result is an unknown acceptance ("timeout") for a send, provider_error for getMe.
    code = {"timeout": "timeout", "connection": "unavailable", "http_503": "unavailable",
            "malformed": "provider_error" if method == "getMe" else "timeout"}[fault]
    retryable = fault != "malformed" or method != "getMe"
    # "connection" here is a REFUSED connection: nothing left this server, so a send is retried, not held (52b24946b).
    ambiguous = method != "getMe" and fault != "connection"
    _assert_result(result, code, retryable, ambiguous)
    assert data is None
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == 5
    if fault == "malformed":
        assert reply.closed is True
    _assert_diagnostic(caplog, code)


@pytest.mark.parametrize("method", ("sendMessage", "sendDocument"))
def test_telegram_connection_lost_mid_send_stays_ambiguous(method, monkeypatch):
    lost = Mock(side_effect=URLError(ConnectionResetError("reset")))
    monkeypatch.setattr(telegram.request, "urlopen", lost)
    monkeypatch.setattr(telegram.request, "build_opener", Mock(return_value=Mock(open=lost)))
    payload = {"chat_id": "123", "text" if method == "sendMessage" else "caption": "Test"}
    result, _data = telegram.call("123:token", method, payload, filename="test.pdf", pdf_bytes=b"%PDF-1.4\n")
    _assert_result(result, "unavailable", True, True)


@pytest.mark.parametrize("site", sites_for("chat_api"), ids=site_id)
@pytest.mark.parametrize("method", ("GET", "POST"))
@pytest.mark.parametrize("fault", _diagnostic_gaps())
def test_shared_chat_transport_failure(site, method, fault, monkeypatch, caplog):
    target = SimpleNamespace(addresses=(object(),), host_header="provider.invalid", request_target="/api")
    connection, _reply = pinned_fault(monkeypatch, chat, fault)
    result = chat.failure_result("slack", lambda: chat.api(method, "https://provider.invalid/api", target=target))
    code = "timeout" if fault in {"timeout", "connection"} else (
        "unavailable" if fault == "http_503" else "provider_error")
    # notification_slack_http.api: a 5xx after a POST may already have been applied, so a POST failure is always ambiguous.
    _assert_result(result, code, fault != "malformed" or method == "POST", method == "POST")
    connection.request.assert_called_once()
    connection.close.assert_called_once()
    _assert_diagnostic(caplog, code)


@pytest.mark.parametrize("site", sites_for("wa_twilio"), ids=site_id)
@pytest.mark.parametrize("fault", [*_diagnostic_gaps(("timeout", "connection")), "http_503", "malformed"])
def test_whatsapp_twilio_failure(site, fault, monkeypatch, caplog):
    send, reply = urllib_fault(monkeypatch, twilio.request, fault, opener=True)
    credentials = SimpleNamespace(username="AC123", password="private")
    data, result = twilio.call(credentials, "https://api.twilio.com/messages", {"Body": "Test"})
    code = {"timeout": "timeout", "connection": "unavailable", "http_503": "unavailable",
            "malformed": "provider_error"}[fault]
    # A 5xx without a Twilio error code may still have been accepted, so it is held as unknown too.
    _assert_result(result, code, fault != "malformed", True)
    assert data is None
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == 10
    if fault == "malformed":
        assert reply.closed is True
    assert_sanitized(caplog.records)
    if fault in {"timeout", "connection"}:
        _assert_diagnostic(caplog, code)


@pytest.mark.parametrize("site", sites_for("wa_meta"), ids=site_id)
@pytest.mark.parametrize("fault", ["timeout", "connection", "http_503", *_diagnostic_gaps(("malformed",))])
def test_whatsapp_meta_failure(site, fault, monkeypatch, caplog):
    config = SimpleNamespace(pk=1, generation=2)
    monkeypatch.setattr(meta, "credentials", lambda _: {"access_token": "private"})
    send, _reply = requests_fault(monkeypatch, meta.requests, "request", fault)
    result, data = meta.graph(config, "POST", "123/messages", payload={})
    code = {"timeout": "timeout", "connection": "unavailable", "http_503": "unavailable",
            "malformed": "provider_error"}[fault]
    _assert_result(result, code, True, True)
    assert data is None
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == (5, 15)
    # Successful-status garbage returns early in the current implementation.
    if fault != "malformed":
        assert [(r.getMessage(), r.configuration_id, r.generation, r.error_code, r.retryable)
                for r in caplog.records if r.name == meta.__name__] == [
                    ("notification.meta_request_failed", 1, 2, code, True)]
    assert_sanitized(caplog.records)
    if fault == "malformed":
        _assert_diagnostic(caplog, code)


@pytest.mark.parametrize("site", sites_for("messaging"), ids=site_id)
@pytest.mark.parametrize("provider", ("twilio", "meta"))
@pytest.mark.parametrize("fault", _diagnostic_gaps())
def test_messaging_transport_failure(site, provider, fault, monkeypatch, caplog):
    send, reply = urllib_fault(monkeypatch, transport.request, fault, opener=True)
    result = transport.send_request(Request("https://provider.invalid", data=b"Test"), provider=provider)
    code = {"timeout": "ambiguous_timeout", "connection": "connection_failed",
            "http_503": "http_503", "malformed": "invalid_response"}[fault]
    ambiguous = fault in {"timeout", "malformed"} or (fault == "http_503" and provider == "meta")
    assert (result.message_id, result.provider_status, result.error_code,
            result.retryable, result.permanent, result.ambiguous) == ("", "", code, True, False, ambiguous)
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == 10
    if fault == "malformed":
        assert reply.closed is True
    _assert_diagnostic(caplog, code)
