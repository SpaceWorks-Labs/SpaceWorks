"""line-web-03-r3 F5, database-free: a recovery code backs up a first factor already proved (the
password or a fresh provider sign-in); it is never the whole re-authentication step-up."""

from contextlib import nullcontext
from types import SimpleNamespace

import pytest
from django.contrib.auth.hashers import make_password
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed

from apps.accounts import mfa_challenge_factors, reauthentication as service
from apps.accounts.mfa_crypto import recovery_codes


class Row(SimpleNamespace):
    failed_attempts, held_until = 0, None  # the count of wrong codes (``mfa_hold``)

    def save(self, update_fields=None):
        self.saved = update_fields


@pytest.fixture
def no_totp(monkeypatch):
    events = []
    monkeypatch.setattr(mfa_challenge_factors.audit_events, "record_auth_event",
                        lambda actor, action, **kwargs: events.append(action))
    monkeypatch.setattr(mfa_challenge_factors, "_totp", lambda row, code: False)
    return events


def test_step_up_without_recovery_never_spends_a_recovery_code(no_totp):
    codes, digests = recovery_codes()
    row = Row(user=object(), recovery_digests=list(digests))
    assert not mfa_challenge_factors.step_up(row, codes[0], recovery=False)
    assert row.recovery_digests == digests and no_totp == []
    assert mfa_challenge_factors.step_up(row, codes[0])
    assert len(row.recovery_digests) == len(codes) - 1


class FakeUser(SimpleNamespace):
    pk = 7
    deletion_requested_at = None

    def has_usable_password(self):
        return self.usable

    def check_password(self, value):
        return value == "right"


@pytest.fixture
def wired(monkeypatch):
    """``verify`` with its database seams replaced; returns the MFA row and the recorded actions."""
    codes, digests = recovery_codes()
    mfa = Row(user=None, enabled_at=timezone.now(), recovery_digests=[make_password(codes[0])])
    actions = []
    state = SimpleNamespace(codes=codes, mfa=mfa, actions=actions, proof=None)
    monkeypatch.setattr(service.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(service, "active", lambda user: None)
    monkeypatch.setattr(service, "binding", lambda request: ("sid", "member"))
    monkeypatch.setattr(service, "current", lambda request, **_more: state.proof)
    monkeypatch.setattr(service, "stamp", lambda request, **_more: actions.append("stamped"))
    # One module serves both callers, so this also records ``step_up``'s auth.mfa_recovery_used.
    monkeypatch.setattr(service.audit_events, "record_auth_event", lambda user, action, **kw: actions.append(action))
    monkeypatch.setattr(service.UserMFA, "objects", SimpleNamespace(
        select_for_update=lambda: SimpleNamespace(filter=lambda **kw: SimpleNamespace(first=lambda: mfa))))
    monkeypatch.setattr(mfa_challenge_factors, "_totp", lambda row, code: False)

    def install(user):
        monkeypatch.setattr(service.User, "objects", SimpleNamespace(
            select_for_update=lambda: SimpleNamespace(get=lambda **kw: user)))
        return SimpleNamespace(user=user)
    state.install = install
    return state


def test_passwordless_account_cannot_step_up_with_a_recovery_code_alone(wired):
    req = wired.install(FakeUser(usable=False))
    with pytest.raises(AuthenticationFailed):
        service.verify(req, code=wired.codes[0])
    assert len(wired.mfa.recovery_digests) == 1 and wired.actions == ["auth.reauthentication_failed"]


def test_passwordless_account_after_a_fresh_provider_sign_in_may_use_a_recovery_code(wired):
    req = wired.install(FakeUser(usable=False))
    wired.proof = SimpleNamespace(social_verified_at=timezone.now())
    assert service.verify(req, code=wired.codes[0])["verified"]
    assert wired.mfa.recovery_digests == [] and wired.actions == ["auth.mfa_recovery_used", "stamped"]


def test_password_account_with_password_may_use_a_recovery_code(wired):
    req = wired.install(FakeUser(usable=True))
    assert service.verify(req, password="right", code=wired.codes[0])["verified"]
    assert wired.mfa.recovery_digests == []
