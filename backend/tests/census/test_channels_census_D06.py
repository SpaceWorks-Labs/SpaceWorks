"""Legacy room/OTP callers: actual HTTP failures, exact rejection and safe logs."""
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from apps.integrations import telegram, webhooks
from apps.integrations.sms import twilio
from tests.census.cases_census_D06 import site_id, sites_for
from tests.census.exemptions_census_D06 import FAULT_EXEMPTIONS
from tests.census.faults_census_D06 import FAULTS, assert_sanitized, pinned_fault, urllib_fault

pytestmark = [pytest.mark.area_notifications, pytest.mark.area_telegram,
              pytest.mark.area_slack, pytest.mark.area_mattermost,
              pytest.mark.area_discord, pytest.mark.area_webhook, pytest.mark.area_sms]


def _faults(defect):
    return list(FAULTS)


@pytest.mark.parametrize("site", sites_for("legacy_telegram"), ids=site_id)
@pytest.mark.parametrize("fault", _faults(
    "CENSUS-D06-1: Telegram room sender accepts malformed 2xx without parsing Bot API acceptance"))
def test_legacy_telegram_refuses_failed_acceptance(site, fault, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    # Credential resolution is configured; the actual HTTP send/response parser runs.
    monkeypatch.setattr(telegram, "resolve_bot_token", lambda *_: "123:private")
    monkeypatch.setattr(telegram, "resolve_chat_id", lambda *_: "-123")
    send, reply = urllib_fault(monkeypatch, telegram.urllib_request, fault)
    with pytest.raises(telegram.TelegramDeliveryError) as caught:
        telegram.send_message(SimpleNamespace(pk=1), "Test")
    assert str(caught.value) == "Telegram delivery failed."
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == 5
    assert [(r.getMessage(), r.makerspace_id, r.error_class) for r in caplog.records
            if r.name == telegram.__name__] == [
                ("Telegram delivery failed.", 1, type(caught.value.__cause__).__name__)]
    assert_sanitized(caplog.records)
    if fault == "malformed":
        assert reply.closed is True


@pytest.mark.parametrize("site", sites_for("otp_sms"), ids=site_id)
@pytest.mark.parametrize("fault", _faults(
    "CENSUS-D06-2: OTP SMS accepts malformed 2xx without a correlatable Twilio message id"))
def test_otp_sms_refuses_failed_acceptance(site, fault, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    row = SimpleNamespace(account_sid="AC" + "a" * 32, from_number="+15555550100",
                          get_auth_token=lambda: "private")
    send, _reply = urllib_fault(monkeypatch, twilio.urllib_request, fault)
    result = twilio.TwilioSmsProvider(row).send(to="+15555550101", body="123456")
    assert result is False
    send.assert_called_once()
    assert send.call_args.kwargs["timeout"] == 10
    expected = "sms_send_rejected" if fault == "http_503" else "sms_send_failed"
    assert [(r.getMessage(), r.provider) for r in caplog.records
            if r.name == twilio.__name__] == [(expected, "twilio")]
    assert_sanitized(caplog.records)


# Empty/malformed webhook response bodies are legal: these room endpoints acknowledge
# via the HTTP status, not a JSON acceptance schema. See EXEMPTIONS in the manifest.
@pytest.mark.parametrize("site,fault", [
    pytest.param(site, fault, id=f"{site.key}-{fault}")
    for site in sites_for("room_webhook") for fault in FAULTS
    if (site.key, fault) not in FAULT_EXEMPTIONS])
@pytest.mark.parametrize("channel", ("slack", "discord", "mattermost", "webhook"))
def test_room_webhook_failure_is_typed_and_logged(site, channel, fault, monkeypatch, caplog):
    caplog.set_level(logging.WARNING)
    target = SimpleNamespace(url="https://provider.invalid/hook", addresses=(object(),),
                             request_target="/hook", host_header="provider.invalid")
    monkeypatch.setattr(webhooks, "resolve_webhook_target", lambda *_: target)
    connection, _reply = pinned_fault(monkeypatch, webhooks, fault)
    space = SimpleNamespace(pk=1)
    destination = SimpleNamespace(pk=2, get_webhook_url=lambda: "https://provider.invalid/hook",
                                  get_signing_secret=lambda: "private")
    with pytest.raises(webhooks.WebhookDeliveryError) as caught:
        if channel == "webhook":
            from datetime import datetime, timezone
            log = SimpleNamespace(destination=destination, makerspace_id=1, pk=3, event="accepted",
                feature="hardware_requests", text_body="Test", payload={},
                created_at=datetime(2026, 1, 1, tzinfo=timezone.utc))
            monkeypatch.setattr(webhooks, "signature_header_for", Mock(return_value="t=1,v1=hash"))
            webhooks.send_signed_webhook(log)
        else:
            webhooks.send_webhook(space, channel=channel, text="Test", destination=destination)
    assert str(caught.value) == "Webhook delivery failed."
    connection.request.assert_called_once()
    connection.close.assert_called_once()
    message = "Signed webhook delivery failed." if channel == "webhook" else "Webhook delivery failed."
    assert [(r.getMessage(), r.makerspace_id, r.destination_id) for r in caplog.records
            if r.name == webhooks.__name__] == [(message, 1, 2)]
    assert_sanitized(caplog.records)
