"""Decision 1129(a): the chat OAuth return authenticates through the signed state, never an account session."""
from datetime import timedelta
from unittest.mock import Mock

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.integrations.notification_proofs import digest
from apps.integrations.notification_slack_oauth import state_for
from apps.integrations.models_endpoints import NotificationEndpointChallenge

pytestmark = pytest.mark.django_db
URL = "/api/v1/integrations/makerspace/{id}/slack/oauth/callback"


def _install_state(c, proof="install-proof"):
    row = NotificationEndpointChallenge.objects.create(
        makerspace=c.space, user=c.user, configuration=c.config, integration_generation=c.config.generation,
        integration_identity=c.config.integration_identity, code_digest=digest(proof),
        expires_at=timezone.now() + timedelta(minutes=10), consented_at=timezone.now(), consent_version="slack-install")
    return row, state_for(row, proof, purpose="install")


def _provider(monkeypatch):
    import config.urls  # noqa: F401 -- bind every view module BEFORE patching, or a lazily imported view keeps the stub for the whole process
    monkeypatch.setattr("apps.integrations.notification_slack.api", Mock(return_value={
        "ok": True, "access_token": "xoxb-new", "team": {"id": "T123"}}))
    monkeypatch.setattr("apps.integrations.notification_api_access.contract_space", lambda *a, **k: None)


def _post(makerspace_id, state):
    return APIClient().post(URL.format(id=makerspace_id), {"code": "provider-code", "state": state}, format="json")


def test_a_valid_state_completes_the_install_without_any_session(chat, monkeypatch):
    c = chat("slack")
    _provider(monkeypatch)
    _row, state = _install_state(c)
    generation = c.config.generation
    response = _post(c.space.pk, state)  # anonymous client: no bearer, no cookie
    assert response.status_code == 200 and response.json() == {"verified": True}
    c.config.refresh_from_db()
    assert c.config.generation == generation + 1
    assert _post(c.space.pk, state).status_code == 400  # single use: the consumed state is refused


def test_browser_return_cannot_consume_install_state_in_a_read_only_space(chat, monkeypatch):
    from apps.space_controls.models import SpaceControlState

    c = chat("slack")
    row, state = _install_state(c)
    SpaceControlState.objects.update_or_create(makerspace=c.space, defaults={
        "read_only_at": timezone.now(), "read_only_source": SpaceControlState.ReadOnlySource.MANUAL,
    })
    provider = Mock(side_effect=AssertionError("read-only installation reached the provider"))
    monkeypatch.setattr("apps.integrations.notification_slack.api", provider)
    response = APIClient().get(URL.format(id=c.space.pk), {"state": state, "code": "provider-code"})

    assert (response.status_code, response.json()["code"]) == (423, "space_read_only")
    provider.assert_not_called()
    row.refresh_from_db()
    assert row.consumed_at is None
    snapshot = (c.config.generation, c.config.integration_identity, c.config.credentials)
    c.config.refresh_from_db()
    assert (c.config.generation, c.config.integration_identity, c.config.credentials) == snapshot


def test_tampered_expired_and_other_space_states_are_refused_identically(chat, monkeypatch):
    c = chat("slack")
    _provider(monkeypatch)
    row, state = _install_state(c)
    refusals = [_post(c.space.pk, state + "x")]  # tampered
    row.expires_at = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["expires_at"])
    refusals.append(_post(c.space.pk, state))  # expired
    other = chat("mattermost")
    _row2, other_state = _install_state(other, "other-space-proof")
    refusals.append(_post(c.space.pk, other_state))  # a state issued for another space
    refusals.append(_post(987654321, state))  # a missing space
    assert {r.status_code for r in refusals} == {400}, [(r.status_code, r.content) for r in refusals]
    assert len({str(r.json()) for r in refusals}) == 1, [r.json() for r in refusals]
    c.config.refresh_from_db()
    assert c.config.get_credentials()["bot_token"] == "private-bot-token"  # nothing was saved
