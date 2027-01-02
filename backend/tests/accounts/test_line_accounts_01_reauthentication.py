from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from apps.accounts import reauthentication_intents as intents
from apps.accounts.models import User


def test_reauthentication_intent_compares_one_credential_snapshot(monkeypatch):
    user = SimpleNamespace(pk=1)
    request = SimpleNamespace(user=user)
    version = uuid4()
    row = SimpleNamespace(
        consumed_at=None,
        expires_at=timezone.now() + timedelta(minutes=1),
        context={"purpose": "enrollment_email", "session_id": "browser", "surface": "member",
                 "origin": "https://example.test", "kind": "member"},
        auth_generation="generation", credential_fingerprint="fingerprint", mfa_version=version,
    )
    users = Mock()
    users.get.return_value = user
    challenges = Mock()
    challenges.filter.return_value.first.return_value = row
    monkeypatch.setattr(User.objects, "select_for_update", lambda: users)
    monkeypatch.setattr(intents.MFAChallenge.objects, "select_for_update", lambda: challenges)
    monkeypatch.setattr(intents, "binding", lambda request: ("browser", "member"))
    monkeypatch.setattr(intents, "context_label", lambda user: "member")
    monkeypatch.setattr(intents, "request_origin", lambda request: "https://example.test")
    snapshot = Mock(return_value={"auth_generation": "generation", "credential_fingerprint": "fingerprint",
                                  "mfa_version": str(version)})
    monkeypatch.setattr(intents, "versions", snapshot)

    assert intents._checked(request, "proof", "enrollment_email") is row
    snapshot.assert_called_once_with(user)


@pytest.mark.parametrize("origin", ["", "https://unregistered.example.test"])
def test_enrollment_mail_requires_registered_origin_before_creating_intent(monkeypatch, origin):
    request = SimpleNamespace(user=object(), auth={"device_grant_id": "device"}, headers={"Origin": origin})
    monkeypatch.setattr(intents, "_member", lambda request: None)
    monkeypatch.setattr(intents, "binding", lambda request: ("device:family", "member"))
    monkeypatch.setattr("apps.makerspaces.cors.member_origin_is_registered", lambda origin: False)
    monkeypatch.setattr("apps.makerspaces.cors.staff_origin_is_registered", lambda origin: False)
    new_intent = Mock()
    monkeypatch.setattr(intents, "_new", new_intent)

    with pytest.raises(PermissionDenied) as raised:
        intents.start_email(request)

    assert raised.value.status_code == 403
    assert raised.value.get_codes() == "permission_denied"
    new_intent.assert_not_called()
