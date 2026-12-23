"""line-web-03-r2 F9, database-free: the ``install`` provider check runs before any write."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations import notification_slack_installation as installation
from apps.integrations.notification_api_serializers import ChannelPatchSerializer
from apps.integrations.notification_slack_http import ProviderFailure

CREDENTIALS = {"bot_token": "private-bot-token", "application_id": "123", "public_key": "AB" * 32,
               "guild_id": "456", "client_secret": "secret"}


@pytest.fixture(autouse=True)
def modules_on(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.guards.require_module", lambda space, key: None)


def test_patch_serializer_accepts_install_flag():
    serializer = ChannelPatchSerializer(data={"credentials": CREDENTIALS, "install": True})
    assert serializer.is_valid(), serializer.errors
    assert serializer.validated_data["install"] is True


def test_accepted_provider_check_normalises_the_credentials(monkeypatch):
    monkeypatch.setattr(installation, "api", Mock(side_effect=[{"id": "123", "verify_key": "ab" * 32}, {"id": "456"}]))
    data = {"enabled": True, "credentials": dict(CREDENTIALS), "integration_identity": "browser-sent"}
    installation.verify_installation(SimpleNamespace(pk=1), "discord", data)
    assert data["credentials"]["public_key"] == "ab" * 32 and data["enabled"] is True
    # The saved installation identity is the one the provider proved, as the old installation route stored it.
    assert data["integration_identity"] == "123:456"


def test_refused_provider_check_raises_before_any_write(monkeypatch):
    monkeypatch.setattr(installation, "api", Mock(return_value={"id": "another-app", "verify_key": "ab" * 32}))
    with pytest.raises(ProviderFailure):
        installation.verify_installation(SimpleNamespace(pk=1), "discord", {"credentials": dict(CREDENTIALS)})


@pytest.mark.parametrize("channel,data", [("telegram", {"credentials": {"bot_token": "x"}}), ("discord", {})])
def test_install_needs_a_chat_installation_channel_and_credentials(channel, data):
    with pytest.raises(ValidationError):
        installation.verify_installation(SimpleNamespace(pk=1), channel, data)
