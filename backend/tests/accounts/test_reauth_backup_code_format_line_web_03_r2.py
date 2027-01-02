"""line-web-03-r2 F8 (decision 2097), database-free: the re-auth code fields take the recovery-code format
the MFA settings define, and ``step_up`` spends a recovery code through the sign-in verifier."""

from types import SimpleNamespace

import pytest
from django.contrib.auth.hashers import make_password

from apps.accounts import mfa_challenge_factors
from apps.accounts.mfa_crypto import is_recovery_code, recovery_codes
from apps.accounts.serializers_reauthentication import (
    ReauthenticationFactorSerializer, ReauthenticationSerializer, ReauthenticationSocialCompleteSerializer,
    ReauthenticationSocialFactorSerializer,
)

BACKUP = "0123456789abcdef0123"


def test_generated_recovery_codes_match_the_published_format():
    codes, _ = recovery_codes()
    assert codes and all(is_recovery_code(code) for code in codes)
    assert not is_recovery_code("123456") and not is_recovery_code("recovery-code") and not is_recovery_code(None)


def test_reauth_code_fields_accept_a_recovery_code():
    assert ReauthenticationSerializer(data={"password": "x", "code": BACKUP}).is_valid()
    assert ReauthenticationSerializer(data={"password": "x", "code": "123456"}).is_valid()
    assert ReauthenticationSocialCompleteSerializer(data={"state": "s", "nonce": "n", "totp": BACKUP}).is_valid()


@pytest.mark.parametrize("code,ok", [("123456", True), (BACKUP, True), ("1234567", False),
                                      ("recovery-code", False), (BACKUP.upper(), False), ("", False)])
def test_social_factor_takes_totp_or_recovery_format(code, ok):
    assert ReauthenticationSocialFactorSerializer(data={"token": "t", "code": code}).is_valid() is ok


def test_phone_factor_still_takes_six_digits_only():
    assert not ReauthenticationFactorSerializer(data={"token": "t", "code": BACKUP}).is_valid()
    assert ReauthenticationFactorSerializer(data={"token": "t", "code": "123456"}).is_valid()


class Row(SimpleNamespace):
    failed_attempts, held_until = 0, None  # the count of wrong codes (``mfa_hold``)

    def save(self, update_fields=None):
        self.saved = update_fields


@pytest.fixture
def audits(monkeypatch):
    events = []
    monkeypatch.setattr(mfa_challenge_factors.audit_events, "record_auth_event",
                        lambda actor, action, **kwargs: events.append(action))
    monkeypatch.setattr(mfa_challenge_factors, "_totp", lambda row, code: False)
    return events


def test_step_up_spends_a_recovery_code_once_and_audits_it(audits):
    row = Row(user=object(), recovery_digests=[make_password(BACKUP)])
    assert mfa_challenge_factors.step_up(row, BACKUP)
    assert row.recovery_digests == [] and row.saved == ["recovery_digests"]
    assert audits == ["auth.mfa_recovery_used"]
    assert not mfa_challenge_factors.step_up(row, BACKUP)
    assert row.failed_attempts == 1  # the spent code counts as a wrong one


def test_step_up_never_hashes_a_code_outside_the_recovery_format(audits, monkeypatch):
    checked = []
    monkeypatch.setattr(mfa_challenge_factors, "check_password", lambda *args: checked.append(args) or False)
    row = Row(user=object(), recovery_digests=[make_password(BACKUP)])
    assert not mfa_challenge_factors.step_up(row, "123456")
    assert not mfa_challenge_factors.step_up(row, "")
    assert checked == [] and audits == []
