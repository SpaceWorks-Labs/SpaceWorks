"""aud-security P2-F6: a remembered device lifts the automatic block only at its own account's sign-in."""

import json
from types import SimpleNamespace
from unittest import mock

import pytest
from django.test import RequestFactory

from apps.accounts import ip_guard, sign_in_target


@pytest.mark.parametrize("named,expected", [("owner", True), ("victim", False), (None, False)])
def test_only_the_named_accounts_own_device_bypasses_the_block(named, expected):
    owner = SimpleNamespace(pk=1, username="owner")
    accounts = {"owner": owner, "victim": SimpleNamespace(pk=2, username="victim"), None: None}

    def lookup(_request, user=None):
        assert user is not None  # never "any live device"
        return SimpleNamespace(device_hmac="d") if user.pk == owner.pk else None

    with mock.patch.object(sign_in_target, "account_for", return_value=accounts[named]), \
            mock.patch("apps.accounts.device_memory.lookup", side_effect=lookup):
        assert ip_guard.device_bypasses_auto_block(RequestFactory().post("/")) is expected


def _request(route, payload):
    request = RequestFactory().post("/", data=payload, content_type="application/json")
    request.resolver_match = SimpleNamespace(view_name=route)
    return request


@pytest.mark.parametrize("payload,expected", [
    (b'{"username": "ada"}', "ada"), (b'{"username": 7}', "7"), (b'{"username": true}', ""), (b"[[[]]]", ""), (b"{", ""), (b"", "")])
def test_the_identifier_is_read_from_a_small_json_object_only(payload, expected):
    request = _request("auth-login", payload)
    assert sign_in_target.identifier_in(sign_in_target.body(request), request) == expected


# --- aud-security R2: a field the route does not read never decides whose device this is ---


@pytest.mark.parametrize("route,field", sorted(
    (route, field) for route, field in sign_in_target.FIELD_BY_ROUTE.items() if field != "identifier"))
def test_an_extra_field_never_changes_whose_device_is_asked(monkeypatch, route, field):
    accounts = {"victim-value": SimpleNamespace(pk=2, username="victim"), "caller": SimpleNamespace(pk=1, username="caller")}
    monkeypatch.setattr(sign_in_target, "_LOOKUPS", {
        name: (lambda value, payload, request: accounts.get(value)) for name in ("username", "email", "phone", "challenge")})
    monkeypatch.setattr("apps.accounts.device_memory.lookup",
                        lambda request, user=None: SimpleNamespace(device_hmac="d") if user.pk == 1 else None)
    others = {name: "caller" for name in ("username", "email", "identifier", "phone", "challenge") if name != field}

    def bypasses(payload):
        request = _request(route, json.dumps(payload))
        if route == "admin:login":  # the /control/ page reads a form and never JSON
            request = RequestFactory().post("/", data=payload)
            request.resolver_match = SimpleNamespace(view_name=route)
        return ip_guard.device_bypasses_auto_block(request)

    assert bypasses({field: "caller"}) is True
    assert bypasses({field: "victim-value", **others}) is False
    assert bypasses(others) is False


def test_every_guarded_route_that_names_an_account_is_listed_and_the_rest_get_no_bypass():
    from django.urls import get_resolver

    from apps.accounts.ip_guard_middleware import guarded

    def walk(patterns):
        for entry in patterns:
            if hasattr(entry, "url_patterns"):
                yield from walk(entry.url_patterns)
            elif guarded(entry.callback, entry.name):
                yield entry.name

    routes = set(walk(get_resolver().url_patterns))
    listed = {name for name in sign_in_target.FIELD_BY_ROUTE if name != "admin:login"}
    assert listed <= routes
    #: These read no account name: a provider token, a passkey, a claim code, a mailed link, an intent id or the signed-in person.
    assert routes - listed == {
        "auth-account-merge-passkey-options", "auth-account-merge-prove", "auth-account-restore-social-complete",
        "auth-claim-redeem", "auth-email-verification-confirm", "auth-email-verification-resend",
        "auth-passkeys-authenticate-options", "auth-passkeys-authenticate-verify", "auth-security-alerts-sign-in",
        "auth-staff-invitation-accept",
        "device-passkey-login", "device-passkey-options", "social-github-browser-callback",
        "social-github-browser-start", "social-github-device", "social-github-device-start", "social-hosted-exchange",
        "social-apple", "social-google", "social-nonce", "social-oidc", "social-oidc-browser-callback", "social-oidc-browser-start",
    }
