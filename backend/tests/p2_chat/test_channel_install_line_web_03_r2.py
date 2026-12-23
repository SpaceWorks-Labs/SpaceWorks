"""line-web-03-r2 F9: Discord/Mattermost settings, credentials and installation in one call.

``PATCH contract-channel`` with ``install: true`` asks the provider first; only then are settings,
credentials and the proved identity written in ``configure``'s one transaction with one audit
entry. A refused installation leaves no credential row behind. PostgreSQL tests.
"""

from unittest.mock import Mock

import pytest
from cryptography.fernet import Fernet
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.audit.models import AuditLog
from apps.integrations.models_endpoints import ChannelConfiguration
from apps.integrations.notification_api_channels import ChannelSettingsView
from tests.accounts.reauth_helpers import reauthenticate
from tests.return_helpers import make_member, make_space

pytestmark = pytest.mark.django_db
CREDENTIALS = {"bot_token": "private-bot-token", "application_id": "123", "public_key": "AB" * 32,
               "guild_id": "456", "client_secret": "secret"}


@pytest.fixture
def manager(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    space = make_space("lw03r2-f9-space")
    space.enabled_modules = sorted(set(space.enabled_modules or []) | {"notifications", "discord", "mattermost"})
    space.save(update_fields=["enabled_modules"])
    return space, make_member("lw03r2-f9-manager", space)


def patch(space, user, body, channel="discord"):
    request = APIRequestFactory().patch("/channels", body, format="json")
    force_authenticate(request, user=user, token=reauthenticate(None, user))
    return ChannelSettingsView.as_view()(request, makerspace_id=space.pk, channel=channel)


def audits(space):
    return AuditLog.objects.filter(action="notification.channel_configured", makerspace=space).count()


def test_refused_installation_leaves_no_credential_row(manager, monkeypatch):
    space, user = manager
    monkeypatch.setattr("apps.integrations.notification_slack_installation.api",
                        Mock(return_value={"id": "another-application", "verify_key": "ab" * 32}))
    response = patch(space, user, {"enabled": True, "room_enabled": True, "credentials": CREDENTIALS, "install": True})
    assert (response.status_code, response.data["code"]) == (400, "provider_error")
    assert not ChannelConfiguration.objects.filter(makerspace=space, channel="discord").exists()
    assert audits(space) == 0


def test_refused_installation_keeps_the_previous_credentials(manager, monkeypatch):
    space, user = manager
    row = ChannelConfiguration.objects.create(makerspace=space, channel="discord", provider="discord",
                                              integration_identity="9:9", generation=3)
    row.set_credentials({"bot_token": "previous-token"})
    row.save(update_fields=["credentials"])
    monkeypatch.setattr("apps.integrations.notification_slack_installation.api",
                        Mock(side_effect=[{"id": "123", "verify_key": "ab" * 32}, {"id": "other-guild"}]))
    response = patch(space, user, {"credentials": CREDENTIALS, "install": True})
    assert response.status_code == 400
    row.refresh_from_db()
    assert (row.generation, row.integration_identity, row.get_credentials()) == (3, "9:9", {"bot_token": "previous-token"})
    assert audits(space) == 0


def test_accepted_installation_saves_everything_once(manager, monkeypatch):
    space, user = manager
    monkeypatch.setattr("apps.integrations.notification_slack_installation.api",
                        Mock(side_effect=[{"id": "123", "verify_key": "ab" * 32}, {"id": "456"}]))
    response = patch(space, user, {"enabled": True, "room_enabled": True, "credentials": CREDENTIALS, "install": True})
    assert response.status_code == 200
    row = ChannelConfiguration.objects.get(makerspace=space, channel="discord")
    assert row.enabled and row.room_enabled and row.integration_identity == "123:456"
    assert row.get_credentials()["public_key"] == "ab" * 32
    assert response.data["generation"] == row.generation and "private-bot-token" not in str(response.data)
    assert audits(space) == 1


def test_install_is_refused_for_a_channel_without_an_installation(manager):
    space, user = manager
    response = patch(space, user, {"credentials": {"bot_token": "x"}, "install": True}, channel="telegram")
    assert response.status_code == 400 and "install" in response.data
    assert not ChannelConfiguration.objects.filter(makerspace=space, channel="telegram").exists()
