"""screens-08 F1 without a database: the auth payload and the write gate agree during the 30-day wait."""
from types import SimpleNamespace

import pytest

from apps.accounts import serializers_payload
from apps.makerspaces import handle_gate, models_profiles, public_profile_handles

UNTIL = "2027-01-22T10:00:00Z"


@pytest.mark.parametrize(("waiting", "expected"), [
    (True, {"handle_required": False, "handle_suggestion": None, "released_handle": "old-name", "handle_wait_until": UNTIL}),
    (False, {"handle_required": True, "handle_suggestion": "ada", "released_handle": None, "handle_wait_until": None}),
])
def test_the_payload_flag_follows_the_release_wait(monkeypatch, waiting, expected):
    user = SimpleNamespace(pk=1, account_kind="member", is_walk_in=False)
    no_claim = SimpleNamespace(filter=lambda **_: SimpleNamespace(
        values_list=lambda *_a, **_k: SimpleNamespace(first=lambda: None), exists=lambda: False))
    monkeypatch.setattr(models_profiles, "PublicHandle", SimpleNamespace(objects=no_claim))
    monkeypatch.setattr(public_profile_handles, "has_handle", lambda _user: False)
    monkeypatch.setattr(public_profile_handles, "in_release_cooldown", lambda _user: waiting)
    monkeypatch.setattr(public_profile_handles, "suggestion_for", lambda _user: "ada")
    monkeypatch.setattr(handle_gate, "released_handle",
                        lambda _user: {"handle": "old-name", "expires_at": UNTIL} if waiting else None, raising=False)
    assert serializers_payload.handle_state(user, True) == {"handle": None, **expected}
