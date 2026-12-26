"""Clerk sign-in (decision 1031): a redirect-flow OIDC provider behind a default-off switch."""

import base64
import hashlib
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import social_jwt
from apps.accounts.models import OidcBrowserAttempt, User
from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_oidc import enabled_providers, redirect_provider_for_slug
from apps.audit.models import AuditLog
from tests.accounts.clerk_helpers import (
    CLIENT_ID, FRONTEND_API, SECRET, Idp, clerk_row, discovery, id_token, jwk, switch_on,
)
from tests.accounts.oidc_browser_helpers import ORIGIN, REDIRECT_URI

pytestmark = pytest.mark.django_db
START = "/api/v1/auth/social/oidc/clerk/authorize"
CALLBACK = "/api/v1/auth/social/oidc/callback"
EMAIL = "clerk-member@example.test"


@pytest.fixture(autouse=True)
def _env(settings):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    settings.AUTH_COOKIE_SECURE = False
    cache.clear()
    switch_on()


def begin():
    return APIClient().post(START, {"redirect_uri": REDIRECT_URI}, format="json", HTTP_ORIGIN=ORIGIN)


def finish(started):
    return APIClient().post(
        CALLBACK, {"code": "auth-code", "state": started.data["state"], "nonce": started.data["nonce"]},
        format="json", HTTP_ORIGIN=ORIGIN)


def run(monkeypatch, row=None, **token_claims):
    row = row or clerk_row()
    idp = Idp(monkeypatch, row)
    started = begin()
    assert started.status_code == 200, started.data
    idp.token = id_token(row, started.data["nonce"], **token_claims)
    return idp, started, finish(started)


def verified_owner(**fields):
    owner = User.objects.create_user(username="owner", email=EMAIL, password="a-long-test-password-1")
    owner.email_verified_at = timezone.now()
    for name, value in fields.items():
        setattr(owner, name, value)
    owner.save()
    return owner


def test_row_derives_issuer_and_jwks_and_keeps_client_id():
    row = clerk_row()
    assert (row.issuer, row.jwks_url) == (FRONTEND_API, f"{FRONTEND_API}/.well-known/jwks.json")
    assert row.client_id == CLIENT_ID and not row.is_hosted
    assert row.client_secret != SECRET and row.get_client_secret() == SECRET  # encrypted at rest
    assert redirect_provider_for_slug("clerk") == row


def test_full_flow_pkce_state_nonce_secret_session_and_audit(monkeypatch):
    row = clerk_row()
    idp = Idp(monkeypatch, row)
    started = begin()
    assert started.status_code == 200, started.data
    query = parse_qs(urlsplit(started.data["authorization_url"]).query)
    attempt = OidcBrowserAttempt.objects.get()
    assert started.data["authorization_url"].startswith(f"{FRONTEND_API}/oauth/authorize?")
    assert query["code_challenge_method"] == ["S256"] and query["client_id"] == [CLIENT_ID]
    assert query["code_challenge"] == [base64.urlsafe_b64encode(
        hashlib.sha256(attempt.code_verifier.encode()).digest()).rstrip(b"=").decode()]
    assert query["state"] and query["nonce"] == [started.data["nonce"]]
    idp.token = id_token(row, started.data["nonce"])
    callback = finish(started)
    assert callback.status_code == 200, callback.data
    assert callback.data["access"] and callback.cookies["refresh_token"].value
    url, sent = idp.posts[0]
    # No method list in discovery: the OIDC default, client_secret_basic (decision 1054, O3).
    basic = base64.b64encode(f"{CLIENT_ID}:{SECRET}".encode()).decode()
    assert url == f"{FRONTEND_API}/oauth/token" and "client_secret" not in sent
    assert idp.headers[0]["Authorization"] == f"Basic {basic}"
    assert sent["code_verifier"] == attempt.code_verifier
    assert User.objects.get(email=EMAIL).social_identities.get().provider == "oidc:clerk"
    assert AuditLog.objects.filter(action="auth.social_login_succeeded", meta__provider="oidc:clerk").exists()
    assert SECRET not in str(list(AuditLog.objects.values_list("meta", flat=True)))


def test_public_application_sends_no_secret(monkeypatch):
    idp, _, callback = run(monkeypatch, clerk_row(secret=""))
    assert callback.status_code == 200 and "client_secret" not in idp.posts[0][1]


@pytest.mark.parametrize("claims", [
    {"nonce": "somebody-else"}, {"nonce": None}, {"iss": "https://evil.example.com"},
    {"aud": "another-client"}, {"exp": 1}, {"sub": None}])
def test_bad_id_token_is_refused_without_session(monkeypatch, claims):
    _, _, callback = run(monkeypatch, **claims)
    assert callback.status_code == 401 and "refresh_token" not in callback.cookies
    assert not User.objects.filter(email=EMAIL).exists()
    assert AuditLog.objects.filter(action="auth.social_login_failed").exists()


def test_unknown_key_is_refused_and_jwks_rotation_is_picked_up(monkeypatch):
    row = clerk_row()
    idp = Idp(monkeypatch, row, keys=[])
    started = begin()
    idp.token = id_token(row, started.data["nonce"], kid="rotated-key")
    assert finish(started).status_code == 401  # kid not in the key set
    monkeypatch.setattr(social_jwt, "_may_refetch", lambda cache_key: True)  # the 30 s between two fetches are over
    idp.keys = [jwk("rotated-key")]  # Clerk rotated: the refresh fetch finds the new key
    started = begin()
    idp.token = id_token(row, started.data["nonce"], kid="rotated-key")
    assert finish(started).status_code == 200


@pytest.mark.parametrize("claim", [{"email_verified": False}, {"email_verified": None}, {"email_verified": "true"}])
def test_unverified_email_never_links_an_existing_account(monkeypatch, claim):
    owner = verified_owner()
    _, _, callback = run(monkeypatch, **claim)
    assert callback.status_code == 409 and "refresh_token" not in callback.cookies
    assert not owner.social_identities.exists()


def test_verified_email_links_an_existing_verified_account(monkeypatch):
    owner = verified_owner()
    _, _, callback = run(monkeypatch)
    assert callback.status_code == 200 and callback.data["outcome"] == "auto_linked"
    assert owner.social_identities.get().provider == "oidc:clerk"


def test_unverified_local_account_is_not_taken_over(monkeypatch):
    owner = User.objects.create_user(username="owner", email=EMAIL, password="a-long-test-password-1")
    _, _, callback = run(monkeypatch)
    assert callback.status_code == 409 and not owner.social_identities.exists()


def test_deactivated_account_gets_no_session(monkeypatch):
    verified_owner(is_active=False)
    _, _, callback = run(monkeypatch)
    assert callback.status_code == 403 and "refresh_token" not in callback.cookies


@pytest.mark.parametrize("status", [User.AccessStatus.RESTRICTED, User.AccessStatus.SUSPENDED])
def test_restricted_and_suspended_follow_the_shared_sign_in_rule(monkeypatch, status):
    from apps.accounts.restricted_admission import state_may_sign_in

    owner = verified_owner(access_status=status)
    _, _, callback = run(monkeypatch)
    # Clerk adds no rule of its own: the same decision every provider makes (decision 361).
    assert (callback.status_code == 200) == bool(state_may_sign_in(owner))
    assert ("refresh_token" in callback.cookies) == (callback.status_code == 200)


def test_switch_off_refuses_and_hides_the_provider():
    clerk_row()
    switch_on(clerk_enabled=False)
    assert enabled_providers() == [] and redirect_provider_for_slug("clerk") is None
    assert begin().status_code == 404
    switch_on(social_enabled=False, clerk_enabled=True)  # social master off beats the Clerk switch
    assert begin().status_code == 404


def test_switch_defaults_off_and_an_unreadable_switch_fails_closed(monkeypatch):
    assert PlatformLoginMethods().clerk_enabled is False
    clerk_row()

    def broken(cls):
        raise RuntimeError("db down")
    monkeypatch.setattr(PlatformLoginMethods, "load", classmethod(broken))
    cache.clear()
    assert redirect_provider_for_slug("clerk") is None


def test_public_config_lists_clerk_only_while_the_switch_is_on():
    clerk_row()
    assert APIClient().get("/api/v1/config").data["social_auth"]["oidc:clerk"]["display_name"] == "Clerk"
    switch_on(clerk_enabled=False)
    assert "oidc:clerk" not in APIClient().get("/api/v1/config").data.get("social_auth", {})


def test_native_apps_are_never_offered_clerk():
    from apps.makerspaces.config_native import native_config

    clerk_row()
    assert native_config()["providers"]["oidc"] == []


def test_clerk_outage_is_a_typed_503_not_a_500(monkeypatch):
    Idp(monkeypatch, clerk_row())

    def down(*args, **kwargs):
        raise requests.ConnectionError("down")
    monkeypatch.setattr("apps.accounts.oidc_pinned_http.pinned_request", down)
    response = begin()
    assert response.status_code == 503 and response.data["code"] == "social_unavailable"


def test_token_endpoint_and_jwks_outage_are_503(monkeypatch):
    row = clerk_row()
    idp = Idp(monkeypatch, row)

    def down(*args, **kwargs):
        raise requests.ConnectionError("down")
    started = begin()
    monkeypatch.setattr("apps.accounts.oidc_pinned_http.pinned_request", down)
    assert finish(started).status_code == 503
    started = begin()
    idp.token = id_token(row, started.data["nonce"])
    monkeypatch.setattr("apps.accounts.oidc_pinned_http.pinned_request",
                        lambda method, url, **kw: idp.post(url, **kw) if method == "post" else down())
    cache.clear()
    assert finish(started).status_code == 503


@pytest.mark.parametrize("override", [
    {"jwks_uri": "https://evil.example.com/jwks"},
    {"token_endpoint": "https://evil.example.com/token"},
    {"authorization_endpoint": "https://evil.example.com/authorize"},
    {"issuer": f"{FRONTEND_API}/"}])
def test_discovery_cannot_move_the_keys_or_the_secret_bearing_endpoint(monkeypatch, override):
    row = clerk_row()
    idp = Idp(monkeypatch, row, document={**discovery(row), **override})
    assert begin().status_code == 503 and idp.posts == []


def test_private_issuer_host_is_refused_before_any_request(monkeypatch):
    clerk_row()
    calls = []
    monkeypatch.setattr("apps.accounts.oidc_pinned_http.pinned_request", lambda *a, **k: calls.append(a))
    monkeypatch.setattr("apps.accounts.hosted_idp_config.socket.getaddrinfo",
                        lambda *a, **k: [(2, 1, 6, "", ("10.0.0.5", 443))])
    assert begin().status_code == 503 and calls == []


def test_unreadable_stored_secret_is_unavailable_not_a_500(monkeypatch):
    row = clerk_row()
    idp = Idp(monkeypatch, row)
    started = begin()
    idp.token = id_token(row, started.data["nonce"])

    def bad(value):
        raise ValueError("wrong key")
    monkeypatch.setattr("apps.accounts.models_oidc.decrypt_value", bad)
    assert finish(started).status_code == 503 and idp.posts == []


def test_client_supplied_id_token_route_refuses_clerk():
    from apps.accounts.social_nonces import SocialAuthUnavailable
    from apps.accounts.views_social_helpers import _verify

    clerk_row()
    with pytest.raises(SocialAuthUnavailable):
        _verify("oidc:clerk", "token", "nonce", "")
