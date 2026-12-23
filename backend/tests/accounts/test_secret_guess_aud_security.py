"""aud-security P2-F3, P2-F4, P2-F5, P2-F7: one rule for every route where a password or a code can be guessed."""

import re
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
from django.apps import apps as django_apps
from django.core.cache import cache
from django.test import RequestFactory
from django.urls import get_resolver
from rest_framework.throttling import BaseThrottle

from apps.accounts import ip_guard, secret_guess
from apps.accounts.security_signals import send_login_refused
from config.client_ip import client_network, get_axes_client_ip, get_throttle_client_ip

#: Code doors that name no password: each carries its own per-account budget beside a per-network one, or counts
#: wrong codes on the row itself (email verification, staff invitation, claim code).
CODE_DOORS = {
    "ResetPasswordConfirmView": {"ScopedRateThrottle", "PasswordResetConfirmEmailThrottle"},
    "PhoneLoginConfirmView": {"PhoneLoginConfirmThrottle", "PhoneConfirmNumberThrottle"},
    "PhoneLinkConfirmView": {"DeploymentUserRateThrottle", "PhoneConfirmNumberThrottle"},
    "AccountRestoreEmailView": {"ScopedRateThrottle", "PasswordResetConfirmEmailThrottle"},
    "AccountRestorePhoneView": {"PhoneLoginConfirmThrottle", "PhoneConfirmNumberThrottle"},
    "MFAVerifyView": {"ScopedRateThrottle", "MFAChallengeThrottle", "MFAUserThrottle"},
    "MFAConfirmView": {"ScopedRateThrottle", "MFAChallengeThrottle", "MFAUserThrottle"},
    "EmailVerificationConfirmView": {"ScopedRateThrottle"},
    "StaffInvitationAcceptView": {"ScopedRateThrottle"},
    "ClaimRedemptionView": {"ScopedRateThrottle"},
}
PASSWORD_VIEWS = {
    "LoginView", "DeviceLoginView", "ChangePasswordView", "AccountDeletionView", "MFAStatusView", "MFARecoveryView",
    "MFADisableView", "ReauthenticationView", "ReauthenticationSocialFactorView", "ReauthenticationPhoneConfirmView",
    "ReauthenticationEnrollmentConfirmView", "AccountMergeStartView", "AccountMergeProveView",
    "AccountMergePasskeyOptionsView",
}
#: Every file that compares a password itself. A new one needs the shared rule (or a tighter cap) and a line here.
REVIEWED_PASSWORD_CHECKS = {
    "accounts/account_merge_passkey.py", "accounts/account_merge_proofs.py", "accounts/auth_backends.py", "accounts/reauthentication.py",
    "accounts/services_mfa.py", "accounts/views_mfa.py", "accounts/views_password.py",
    "makerspaces/station_credentials.py",  # KioskStationRevealThrottle: five an hour
    "tenant_migration/tenant_restore_superadmin.py",  # superadmin restore only
}


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


def _views(patterns=None):
    for entry in get_resolver().url_patterns if patterns is None else patterns:
        if hasattr(entry, "url_patterns"):
            yield from _views(entry.url_patterns)
        elif getattr(entry.callback, "cls", None) is not None:
            yield entry.callback.cls


def _request(ip="203.0.113.9", path="/", **headers):
    return RequestFactory().post(path, REMOTE_ADDR=ip, **headers)


def _drf(user=None, data=None, ip="203.0.113.9", method="POST"):
    raw = _request(ip)
    return SimpleNamespace(method=method, user=user or SimpleNamespace(is_authenticated=False), data=data or {},
                           META=raw.META, headers=raw.headers, COOKIES={}, _request=raw)


def test_every_mounted_guessing_route_carries_the_rule():
    mounted = {cls.__name__: cls for cls in _views() if cls.__module__.startswith("apps.accounts.")}
    missing = (PASSWORD_VIEWS | set(CODE_DOORS)) - set(mounted)
    assert not missing, missing
    for name in PASSWORD_VIEWS:
        assert "SecretGuessThrottle" in {item.__name__ for item in mounted[name].throttle_classes}, name
    for name, expected in CODE_DOORS.items():
        assert expected <= {item.__name__ for item in mounted[name].throttle_classes}, name


def test_no_new_file_compares_a_password_without_the_rule():
    root = Path(django_apps.get_app_config("accounts").path).parent
    found = {path.relative_to(root).as_posix() for path in root.rglob("*.py")
             if re.search(r"\.check_password\(", path.read_text(encoding="utf-8"))}
    assert found == REVIEWED_PASSWORD_CHECKS


def test_a_signed_in_person_gets_twenty_wrong_guesses_an_hour_on_any_step_up():
    person = SimpleNamespace(is_authenticated=True, username="ada", pk=7)
    throttle = secret_guess.SecretGuessThrottle()
    for _ in range(20):
        assert throttle.allow_request(_drf(person), None)
        secret_guess.step_up_failed(_request(), person)
    assert not throttle.allow_request(_drf(person), None)
    assert throttle.allow_request(_drf(person, method="GET"), None)
    assert throttle.allow_request(_drf(SimpleNamespace(is_authenticated=True, username="bo")), None)


def test_one_account_is_capped_across_networks_but_its_own_device_still_signs_in():
    account = SimpleNamespace(username="ada", pk=7)
    throttle = secret_guess.SecretGuessThrottle()
    with mock.patch.object(secret_guess.sign_in_target, "account_for", return_value=account):
        for number in range(100):
            assert throttle.allow_request(_drf(data={"username": "ada@example.test"}), None)
            send_login_refused(_request(f"198.51.100.{number}"), "ada", "password")
        assert not throttle.allow_request(_drf(data={"username": "ada@example.test"}), None)
        with mock.patch.object(ip_guard, "remembered_for", return_value=True):
            assert throttle.allow_request(_drf(data={"username": "ada"}), None)


def test_one_network_is_capped_across_accounts_and_an_ipv6_network_is_its_64():
    throttle = secret_guess.SecretGuessThrottle()
    for number in range(secret_guess.NETWORK_LIMIT):
        secret_guess.record(_request(f"2001:4860:1:2::{number + 1:x}"), f"person-{number}", secret_guess.DOOR)
    person = SimpleNamespace(is_authenticated=True, username="nobody")
    assert not throttle.allow_request(_drf(person, ip="2001:4860:1:2::ffff"), None)
    assert throttle.allow_request(_drf(person, ip="2001:4860:1:3::1"), None)


def test_merge_guesses_share_one_budget_per_target_account():
    for number in range(5):
        assert not secret_guess.exhausted(secret_guess.MERGE, "target")
        send_login_refused(_request(f"198.51.100.{number}"), SimpleNamespace(username="target"), "merge_proof_failed")
    assert secret_guess.exhausted(secret_guess.MERGE, "target")
    # The owner's own step-up is untouched, and the sign-in counters did see the guesses.
    assert not secret_guess.exhausted(secret_guess.SESSION, "target")
    assert ip_guard.failures(ip_guard.client_source(_request("192.0.2.1")), "target") == 5


@pytest.mark.parametrize("address,expected", [
    ("2001:db8::1", "2001:db8::"), ("2001:db8::ffff:1", "2001:db8::"), ("2001:db8:0:1::1", "2001:db8:0:1::"),
    ("203.0.113.5", "203.0.113.5"), ("::ffff:203.0.113.5", "203.0.113.5"), ("nonsense", "nonsense")])
def test_an_ipv6_client_is_counted_by_its_64(address, expected):
    assert client_network(address) == expected
    request = SimpleNamespace(META={"REMOTE_ADDR": address}, headers={})
    assert BaseThrottle().get_ident(request) == expected
    assert get_axes_client_ip(request) == expected
    assert get_throttle_client_ip(request) == address  # exact rules still see the address itself
