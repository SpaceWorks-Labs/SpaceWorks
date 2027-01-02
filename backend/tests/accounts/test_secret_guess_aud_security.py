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

from apps.accounts import ip_guard, secret_guess, turnstile
from apps.accounts.ip_guard_middleware import LoginIPGuardMiddleware
from apps.accounts.login_security_contract import IP_ALLOW
from apps.accounts.security_signals import send_login_refused
from apps.accounts.throttles import DoorRateThrottle
from apps.accounts.views_device import DeviceLoginView
from apps.accounts.views_login import LoginView
from apps.accounts.views_reauthentication import ReauthenticationView
from config.client_ip import client_network, get_axes_client_ip, get_throttle_client_ip

#: Code doors that name no password: each carries its own per-account budget beside a per-network one, or counts
#: wrong codes on the row itself (email verification, staff invitation, claim code).
CODE_DOORS = {
    "ResetPasswordConfirmView": {"DoorRateThrottle", "PasswordResetConfirmEmailThrottle"},
    "PhoneLoginConfirmView": {"PhoneLoginConfirmThrottle", "PhoneConfirmNumberThrottle"},
    "PhoneLinkConfirmView": {"DeploymentUserRateThrottle", "PhoneConfirmNumberThrottle"},
    "AccountRestoreEmailView": {"DoorRateThrottle", "PasswordResetConfirmEmailThrottle"},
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


def _drf(user=None, data=None, ip="203.0.113.9", method="POST", route="auth-login"):
    raw = _request(ip)
    return SimpleNamespace(method=method, user=user or SimpleNamespace(is_authenticated=False), data=data or {},
                           META=raw.META, headers=raw.headers, COOKIES={}, _request=raw,
                           resolver_match=SimpleNamespace(view_name=route))


@pytest.fixture(autouse=True)
def no_ip_rules(monkeypatch):
    monkeypatch.setattr("apps.accounts.ip_rules.active_rules", lambda: [])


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


def _spend_network(ip="203.0.113.9"):
    for number in range(secret_guess.NETWORK_LIMIT):
        secret_guess.record(_request(ip), f"person-{number}", secret_guess.DOOR)


def test_one_network_is_capped_across_accounts_and_an_ipv6_network_is_its_64():
    throttle = secret_guess.SecretGuessThrottle()
    for number in range(secret_guess.NETWORK_LIMIT):
        secret_guess.record(_request(f"2001:4860:1:2::{number + 1:x}"), f"person-{number}", secret_guess.DOOR)
    with mock.patch.object(secret_guess.sign_in_target, "account_for", return_value=None):
        assert not throttle.allow_request(_drf(data={"username": "new"}, ip="2001:4860:1:2::ffff"), LoginView())
        assert throttle.allow_request(_drf(data={"username": "new"}, ip="2001:4860:1:3::1"), LoginView())


# --- R1: the route decides which budget counts, not a token the caller sends along ---


@pytest.mark.parametrize("view,route", [(LoginView, "auth-login"), (DeviceLoginView, "device-login")])
def test_an_access_token_of_ones_own_does_not_lift_the_named_accounts_limit(view, route):
    for number in range(100):
        secret_guess.record(_request(f"198.51.100.{number}"), "ada", secret_guess.DOOR)
    mallory = SimpleNamespace(is_authenticated=True, username="mallory", pk=3)
    with mock.patch.object(secret_guess.sign_in_target, "account_for",
                           return_value=SimpleNamespace(username="ada", pk=7)):
        for user in (None, mallory):
            request = _drf(user, data={"username": "ada"}, route=route)
            assert not secret_guess.SecretGuessThrottle().allow_request(request, view())


def test_an_access_token_brings_no_budget_of_its_own_at_a_sign_in_door():
    throttle = DoorRateThrottle()
    throttle.scope = "login"
    keys = {throttle.get_cache_key(_drf(user), None) for user in (
        None, SimpleNamespace(is_authenticated=True, username="a", pk=1), SimpleNamespace(is_authenticated=True, username="b", pk=2))}
    assert len(keys) == 1
    views = {cls.__name__: cls for cls in _views()}
    for name in ("LoginView", "ForgotPasswordView", "ResetPasswordConfirmView", "MemberSignUpView", "AccountRestoreEmailView"):
        assert DoorRateThrottle in views[name].throttle_classes, name


# --- R3, decision 2275: a noisy network slows down only unknown sign-ins there ---


def test_a_spent_network_stops_unknown_sign_ins_and_nobody_else(monkeypatch):
    _spend_network()
    throttle, person = secret_guess.SecretGuessThrottle(), SimpleNamespace(is_authenticated=True, username="bo", pk=5)
    account = SimpleNamespace(username="ada", pk=7)
    monkeypatch.setattr(secret_guess.sign_in_target, "account_for", lambda data, request: account)
    assert not throttle.allow_request(_drf(data={"username": "ada"}), LoginView())
    assert not throttle.allow_request(_drf(person), SimpleNamespace(guess_kind=secret_guess.MERGE))
    assert throttle.allow_request(_drf(person), ReauthenticationView())
    with mock.patch.object(ip_guard, "remembered_for", side_effect=lambda request, user: user is account):
        assert throttle.allow_request(_drf(data={"username": "ada"}), LoginView())
    monkeypatch.setattr("apps.accounts.ip_rules.active_rules", lambda: [("203.0.113.0/24", IP_ALLOW, None)])
    assert throttle.allow_request(_drf(data={"username": "ada"}), LoginView())
    for _ in range(100):  # an ALLOW rule lifts the network's limit, never the account's
        secret_guess.record(_request(), "ada", secret_guess.DOOR)
    assert not throttle.allow_request(_drf(data={"username": "ada"}), LoginView())


@pytest.mark.parametrize("result,mode,refused,allowed", [
    ("missing", "open", 400, None), ("invalid", "open", 400, None), ("ok", "open", None, True),
    ("unavailable", "open", None, False)])  # Cloudflare is down: nothing was proven, so the limit stands
def test_a_spent_network_is_asked_for_the_captcha_before_it_is_refused(monkeypatch, settings, result, mode, refused, allowed):
    settings.TURNSTILE_SITE_KEY, settings.TURNSTILE_SECRET_KEY, settings.TURNSTILE_FAIL_MODE = "k", "s", mode
    settings.TURNSTILE_AFTER_FAILURES = 10_000  # the 15-minute count is quiet again; the hourly one is not
    _spend_network()
    monkeypatch.setattr(turnstile, "token_hosts", lambda request, route: frozenset({"app.example"}))
    monkeypatch.setattr(turnstile, "space_mode", lambda host: "off")
    monkeypatch.setattr(turnstile, "verify", lambda *args: result)
    monkeypatch.setattr(ip_guard, "active_block", lambda source: None)
    monkeypatch.setattr("apps.accounts.ip_guard_middleware._audit_captcha_failure", lambda source: None)
    monkeypatch.setattr(secret_guess.sign_in_target, "account_for", lambda data, request: None)
    drf = _drf(data={"username": "new"})
    drf._request.resolver_match = drf.resolver_match
    answer = LoginIPGuardMiddleware(None).process_view(drf._request, LoginView.as_view(), (), {})
    assert (answer.status_code if answer else None) == refused
    if refused is None:
        assert secret_guess.SecretGuessThrottle().allow_request(drf, LoginView()) is allowed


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


# --- R8: every per-client limit counts an IPv6 client by its /64 ---------------------


def test_oauth_and_readiness_limits_share_one_budget_per_ipv6_network(monkeypatch):
    from apps.apiclients import person_auth, urls_tokens
    from apps.operations.views_health import ReadinessThrottle

    keys = []
    monkeypatch.setattr(person_auth, "_throttle", keys.append)
    view = urls_tokens._protocol_view(SimpleNamespace(as_view=lambda: lambda request, *args, **kwargs: "answer"))
    requests = [_request(ip) for ip in ("2001:4860:1:2::1", "2001:4860:1:2::ffff", "2001:4860:1:3::1")]
    assert [view(request) for request in requests] == ["answer"] * 3
    ready = [ReadinessThrottle().get_cache_key(request, None) for request in requests]
    for found in (keys, ready):
        assert found[0] == found[1] != found[2]


def test_the_exact_address_is_used_only_where_an_address_is_meant():
    root = Path(django_apps.get_app_config("accounts").path).parent
    found = {path.relative_to(root).as_posix() for path in root.rglob("*.py")
             if "get_throttle_client_ip(" in path.read_text(encoding="utf-8")
             and "client_network(get_throttle_client_ip(" not in path.read_text(encoding="utf-8")}
    #: IP rules and staff networks match an address; claims and API-client telemetry record one; the guard makes its own /64.
    assert found == {
        "accounts/admin_ip_access.py", "accounts/ip_guard.py", "accounts/ip_rules.py", "accounts/staff_network.py",
        "accounts/views_claim.py", "accounts/views_platform_ip_access.py", "apiclients/telemetry.py"}
