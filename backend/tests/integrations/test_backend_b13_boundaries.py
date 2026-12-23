"""B13 F5, F6, F8, F9: outbound and callback boundaries. Database-free."""
import hashlib
import hmac
import json
import socket
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations import transient_mail, webhooks
from apps.integrations.mail_providers.webhook_signatures import verify
from apps.integrations.notification_mattermost_http import resolve_server

KEY = {"webhook_signing_key": "signing-key"}


def _mailgun(token, event_id, event="delivered"):
    stamp = str(int(time.time()))
    signature = hmac.new(b"signing-key", (stamp + token).encode(), hashlib.sha256).hexdigest()
    return json.dumps({"signature": {"timestamp": stamp, "token": token, "signature": signature},
                       "event-data": {"id": event_id, "event": event,
                                      "message": {"headers": {"message-id": "message"}}}}).encode()


def test_a_mailgun_signature_cannot_be_replayed_with_another_event():
    assert verify("mailgun", _mailgun("replay-token", "first"), {}, KEY).status == "delivered"
    assert verify("mailgun", _mailgun("replay-token", "first"), {}, KEY).event_id == "first"  # provider retry
    with pytest.raises(ValueError):
        verify("mailgun", _mailgun("replay-token", "second", "complained"), {}, KEY)


def test_an_unpublished_transient_sms_leaves_a_failed_record(monkeypatch):
    from apps.integrations import models_tracking, tasks_transient

    monkeypatch.setattr(tasks_transient.deliver_transient_sms_task, "delay", Mock(side_effect=OSError("down")))
    create = Mock()
    monkeypatch.setattr(models_tracking.SmsSendLog.objects, "create", create)
    transient_mail._publish_sms("sealed", "authentication")
    create.assert_called_once_with(purpose="authentication", provider_source="platform", status="failed")


@pytest.mark.parametrize("address,family", [("64:ff9b::a9fe:a9fe", socket.AF_INET6),
                                            ("224.0.0.1", socket.AF_INET)])
def test_mattermost_refuses_nat64_and_multicast_addresses(address, family, monkeypatch, settings):
    settings.NOTIFICATION_MATTERMOST_ALLOW_PRIVATE_HOSTS = False
    answer = [(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, 443))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: answer)
    with pytest.raises(ValidationError):
        resolve_server("https://chat.example.org", "/api/v4/users/me")


def test_a_signed_webhook_never_follows_a_redirect(monkeypatch):
    post = Mock(return_value=(302, "https://elsewhere.example.net/hook"))
    monkeypatch.setattr(webhooks, "resolve_webhook_target", lambda url: SimpleNamespace(url=url))
    monkeypatch.setattr(webhooks, "_post_to_target", post)
    with pytest.raises(webhooks.WebhookDeliveryError):
        webhooks._deliver("https://hooks.example.org/in", b"{}", {webhooks.SIGNATURE_HEADER: "t=1,v1=a"})
    assert post.call_count == 1
