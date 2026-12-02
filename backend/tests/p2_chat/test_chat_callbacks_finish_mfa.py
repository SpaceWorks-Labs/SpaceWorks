"""MEMBER-FINISH-A (decisions 1208, 1220): the Discord and Mattermost OAuth returns and the Slack install start.

The Discord and Mattermost return routes are provider-only and never complete anything themselves (personal linking
goes through the authenticated challenge verify route), so their live answer for a configured channel is exactly a 400
`proof` refusal and no endpoint is written. Closed: the channel's module switched off is the typed 404 `module_disabled`;
an unknown space looks like any other bad state (the same 400). Slack install start is manager-only and refuses a channel
without its app credentials (400 `channel`) and a channel whose module is off (404 `module_disabled`).
"""
import pytest
from django.urls import reverse
from rest_framework.test import APIClient

from apps.integrations.models_endpoints import NotificationEndpoint
from tests.accounts.reauth_helpers import force_recent_authenticate

pytestmark = pytest.mark.django_db
BODY = {"code": "provider-code", "state": "state-never-issued"}
PROOF = "Complete personal linking through the authenticated challenge verify route."


def _module_off(space, channel):
    space.enabled_modules = [key for key in space.enabled_modules if key != channel]
    space.save(update_fields=["enabled_modules"])


def test_the_discord_oauth_return_is_a_400_proof_refusal_for_a_configured_channel_and_stores_nothing(chat):
    c = chat("discord")
    before = NotificationEndpoint.objects.count()
    url = reverse("notification-discord-oauth", kwargs={"makerspace_id": c.space.pk})
    live = APIClient().post(url, BODY, format="json")
    assert live.status_code == 400 and PROOF in str(live.json())
    unknown = APIClient().post(reverse("notification-discord-oauth", kwargs={"makerspace_id": 987654}), BODY, format="json")
    assert (unknown.status_code, str(unknown.json())) == (400, str(live.json()).replace(PROOF, "Invalid or expired OAuth state."))
    assert NotificationEndpoint.objects.count() == before


def test_the_discord_oauth_return_is_the_typed_404_module_disabled_when_the_module_is_off(chat):
    c = chat("discord")
    _module_off(c.space, "discord")
    closed = APIClient().post(reverse("notification-discord-oauth", kwargs={"makerspace_id": c.space.pk}), BODY, format="json")
    assert (closed.status_code, closed.json()["code"], closed.json()["module"]) == (404, "module_disabled", "discord")


def test_the_mattermost_oauth_return_is_a_400_proof_refusal_for_a_configured_channel_and_stores_nothing(chat):
    c = chat("mattermost")
    before = NotificationEndpoint.objects.count()
    url = reverse("notification-mattermost-oauth", kwargs={"makerspace_id": c.space.pk})
    live = APIClient().post(url, BODY, format="json")
    assert live.status_code == 400 and PROOF in str(live.json())
    unknown = APIClient().post(reverse("notification-mattermost-oauth", kwargs={"makerspace_id": 987654}), BODY, format="json")
    assert (unknown.status_code, str(unknown.json())) == (400, str(live.json()).replace(PROOF, "Invalid or expired OAuth state."))
    assert NotificationEndpoint.objects.count() == before


def test_the_mattermost_oauth_return_is_the_typed_404_module_disabled_when_the_module_is_off(chat):
    c = chat("mattermost")
    _module_off(c.space, "mattermost")
    closed = APIClient().post(reverse("notification-mattermost-oauth", kwargs={"makerspace_id": c.space.pk}), BODY, format="json")
    assert (closed.status_code, closed.json()["code"], closed.json()["module"]) == (404, "module_disabled", "mattermost")


def test_the_slack_install_start_is_201_for_a_configured_app_and_closed_without_credentials_or_with_the_module_off(chat):
    c = chat("slack")
    client = APIClient()
    force_recent_authenticate(client, c.user)
    url = reverse("notification-slack-install", kwargs={"makerspace_id": c.space.pk})
    live = client.post(url)
    assert live.status_code == 201 and "code_challenge=" in live.json()["connect_url"]
    creds = c.config.get_credentials()
    creds.pop("client_secret")
    c.config.set_credentials(creds)
    c.config.save(update_fields=["credentials"])
    unconfigured = client.post(url)
    assert unconfigured.status_code == 400 and "Configure Slack app credentials first." in str(unconfigured.json())
    _module_off(c.space, "slack")
    off = client.post(url)
    assert (off.status_code, off.json()["code"], off.json()["module"]) == (404, "module_disabled", "slack")
