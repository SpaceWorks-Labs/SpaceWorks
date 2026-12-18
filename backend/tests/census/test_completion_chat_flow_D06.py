"""Chat timeouts cross the real canonical delivery worker and retain retry intent."""
import logging
import socket

import pytest

from apps.integrations import notification_slack_http as slack_http
from apps.integrations import notification_telegram_transport as telegram_http
from apps.integrations.notification_delivery import send
from apps.integrations.notification_providers import PROVIDERS
from apps.integrations.notification_slack import SlackProvider, workspace_identity
from apps.integrations.notification_telegram import TelegramProvider
from tests.census.completion_notification_flow_D06 import assert_failed_attempt, queue, snapshot
from tests.census.faults_census_D06 import assert_sanitized, pinned_fault, urllib_fault
from tests.notifications_contract.conftest import contract  # noqa: F401

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_telegram, pytest.mark.area_slack]


@pytest.mark.parametrize("family", ("telegram", "chat_api"))
def test_chat_worker_retains_retry_and_domain(family, contract, monkeypatch, caplog, settings):
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    c = contract
    channel = "telegram" if family == "telegram" else "slack"
    c.config.channel, c.config.provider = channel, channel
    c.config.integration_identity = "bot-123" if family == "telegram" else workspace_identity("T123")
    c.config.set_credentials({"bot_token": "123:token"} if family == "telegram" else {
        "bot_token": "token", "team_id": "T123", "client_id": "client",
        "client_secret": "secret", "signing_secret": "secret"})
    c.config.save()
    c.endpoint.channel, c.endpoint.provider = channel, channel
    c.endpoint.destination, c.endpoint.provider_subject = "123", "123"
    c.endpoint.integration_identity = c.config.integration_identity
    c.endpoint.save()
    monkeypatch.setitem(PROVIDERS, (channel, channel), TelegramProvider if family == "telegram" else SlackProvider)
    row = queue(c.space, c.user, c.config, c.endpoint, "contract.test")
    before = snapshot()
    if family == "telegram":
        selected, _reply = urllib_fault(monkeypatch, telegram_http.request, "timeout")
        transport = telegram_http
    else:
        monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))])
        connection, _reply = pinned_fault(monkeypatch, slack_http, "timeout")
        selected, transport = connection.request, slack_http
    caplog.set_level(logging.WARNING)
    send(row.pk)
    selected.assert_called_once()
    # notification_delivery.settle: an ambiguous result on an addressed chat channel is HELD, never retried, so a
    # timeout cannot double-send private content (same contract as the Twilio/Meta flows).
    assert_failed_attempt(row, state="held", code="timeout", ambiguous=True, retryable=False, before=before)
    assert [r.__dict__.get("error_code") for r in caplog.records if r.name == transport.__name__] == ["timeout"]
    send(row.pk)
    selected.assert_called_once()  # A held addressed message has no replay authority.
    assert_sanitized(caplog.records)
