"""A Slack app with token rotation is refused at install, before anything is saved (B13-r3 F3). Database-free."""
from types import SimpleNamespace

import pytest
from rest_framework.exceptions import ValidationError

from apps.integrations import notification_slack, notification_slack_oauth


def _install(monkeypatch, extra):
    saved = []
    monkeypatch.setattr(notification_slack, "read_state", lambda *a, **k: (SimpleNamespace(pk=1), "code"))
    monkeypatch.setattr(notification_slack_oauth, "claim_install", lambda *a: object())
    monkeypatch.setattr(notification_slack_oauth, "save_install", lambda *a: saved.append(a))
    monkeypatch.setattr(notification_slack, "credentials_for", lambda config: {"client_id": "c"})
    monkeypatch.setattr(notification_slack, "redirect_uri", lambda *a: "https://spaces.example.org/slack")
    monkeypatch.setattr(notification_slack, "verifier", lambda code: "v")
    monkeypatch.setattr(notification_slack, "api", lambda *a, **k: {
        "ok": True, "access_token": "xoxb-1", "team": {"id": "T1"}, **extra})
    notification_slack.complete_install(SimpleNamespace(makerspace_id=1), {"state": "s", "code": "c"})
    return saved


@pytest.mark.parametrize("extra", [{"expires_in": 43200, "refresh_token": "xoxe-1"}, {"expires_in": 43200}])
def test_a_rotating_token_is_refused_and_nothing_is_saved(monkeypatch, extra):
    with pytest.raises(ValidationError, match="token rotation"):
        _install(monkeypatch, extra)


def test_a_lasting_token_is_saved(monkeypatch):
    assert len(_install(monkeypatch, {})) == 1
