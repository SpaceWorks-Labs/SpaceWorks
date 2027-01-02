"""Real OAuth/JWKS failures burn their proof once without creating an identity."""
import base64
import json
import logging

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import github_http, social_jwt
from apps.accounts.models import DeviceGrant, User
from apps.accounts.models_oidc_browser import OidcBrowserAttempt
from apps.accounts.models_social import PlatformSocialAuthSettings, SocialIdentity
from apps.audit.models import AuditLog
from tests.census.faults_census_D06 import FAULTS, assert_sanitized, requests_fault

pytestmark = [pytest.mark.django_db, pytest.mark.area_auth, pytest.mark.area_member_accounts]
ORIGIN = "http://localhost:5000"


class SocialFlowDiagnosticFailure(AssertionError):
    pass


def parameters():
    for family in ("github_oauth", "social_jwks"):
        for fault in FAULTS:
            marks = ()
            yield pytest.param(family, fault, id=f"{family}-{fault}", marks=marks)


def _configure(settings):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    settings.AUTH_COOKIE_SECURE = False
    settings.FRONTEND_BASE_URL = ORIGIN
    row = PlatformSocialAuthSettings.load()
    row.google_web_client_id = "google-web-client"
    row.github_client_id = "github-census-client"
    row.set_github_client_secret("census-secret")
    row.save()
    cache.clear()


def _raw_token():
    # Only the unverified header is consumed before the failed JWKS fetch.
    # A fabricated signature must never reach a successful login in this test.
    encode = lambda value: base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()
    return encode({"alg": "RS256", "kid": "census-key"}) + "." + encode({"sub": "census"}) + ".c2ln"


@pytest.mark.parametrize("family,fault", list(parameters()))
def test_social_outage_refuses_identity_creation_and_records_failure(family, fault, settings, monkeypatch, caplog):
    _configure(settings)
    client = APIClient()
    if family == "github_oauth":
        nonce = "census-browser-nonce-" + "a" * 43
        started = client.post("/api/v1/auth/social/github/authorize",
            {"redirect_uri": ORIGIN + "/member", "nonce": nonce}, format="json", HTTP_ORIGIN=ORIGIN)
        assert started.status_code == 200
        body = {"code": "authorization-code", "state": started.data["state"], "nonce": nonce}
        url, provider = "/api/v1/auth/social/github/callback", "github"
        selected, _reply = requests_fault(monkeypatch, github_http.requests, "post", fault)
        attempt = OidcBrowserAttempt.objects.get(provider="github")
        assert attempt.consumed_at is None
    else:
        started = client.post("/api/v1/auth/social/nonce", {"provider": "google", "surface": "member",
            "delivery": "web", "client_platform": "web"}, format="json", HTTP_ORIGIN=ORIGIN)
        assert started.status_code == 200
        body = {"id_token": _raw_token(), "nonce": started.data["nonce"], "surface": "member",
                "delivery": "web", "client_platform": "web"}
        url, provider = "/api/v1/auth/social/google", "google"
        selected, _reply = requests_fault(monkeypatch, social_jwt.requests, "get", fault)
    models = (User, SocialIdentity, DeviceGrant)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    audit_ids = set(AuditLog.objects.values_list("pk", flat=True))
    caplog.set_level(logging.WARNING)
    response = client.post(url, body, format="json", HTTP_ORIGIN=ORIGIN)
    selected.assert_called_once()
    assert (response.status_code, response.data["code"]) == (503, "social_unavailable")
    assert "access" not in response.data and "refresh_token" not in response.cookies
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    if family == "github_oauth":
        attempt.refresh_from_db()
        assert attempt.consumed_at is not None
    failures = list(AuditLog.objects.exclude(pk__in=audit_ids).order_by("pk").values_list("action", "meta"))
    expected = [("auth.social_login_failed", provider, "provider_unavailable")]
    if family == "github_oauth":
        expected.insert(0, ("auth.oidc_browser_attempt_consumed", provider, None))
    actual = [(action, meta.get("provider"), meta.get("reason")) for action, meta in failures]
    if actual != expected:
        raise SocialFlowDiagnosticFailure(f"Expected refusal audit {expected!r}, got {actual!r}")
    logs = [r for r in caplog.records if r.name == (github_http.__name__ if family == "github_oauth" else social_jwt.__name__)]
    if len(logs) != 1:
        raise SocialFlowDiagnosticFailure("Expected one sanitized provider-unavailable diagnostic")
    assert_sanitized(caplog.records)
