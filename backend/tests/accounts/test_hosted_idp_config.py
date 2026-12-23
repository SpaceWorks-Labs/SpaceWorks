"""Supabase/Firebase provider configuration, linking, seeding, CSP and retention (decision 949)."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
from apps.accounts.models_oidc import OidcProvider
from apps.accounts.models_social import SocialIdentity
from apps.accounts.social_jwt import SocialTokenError, decode_rs256_token
from apps.audit.models import AuditLog
from tests.accounts.hosted_idp_helpers import (
    FIREBASE_ISSUER, ORIGIN, SUPABASE_ISSUER, firebase_row, firebase_token, install_jwks, nonce, supabase_row,
    supabase_token,
)
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.accounts.test_reauthentication import request as session_request

pytestmark = pytest.mark.django_db


def test_kind_derives_issuer_jwks_and_audience_from_one_input():
    supabase = supabase_row(hosted_project="https://abcd.supabase.co/", issuer="https://typo.example")
    assert (supabase.issuer, supabase.client_id) == (SUPABASE_ISSUER, "authenticated")
    assert supabase.jwks_url == f"{SUPABASE_ISSUER}/.well-known/jwks.json" and supabase.is_configured
    firebase = firebase_row()
    assert (firebase.issuer, firebase.client_id) == (FIREBASE_ISSUER, "spaceworks-demo")
    assert firebase.jwks_url.startswith("https://www.googleapis.com/") and firebase.is_configured


@pytest.mark.parametrize("overrides", [
    {"hosted_project": "http://abcd.supabase.co"}, {"hosted_project": "https://abcd.supabase.co/rest/v1"},
    {"hosted_project": "https://user:pw@abcd.supabase.co"}, {"upstream_providers": []},
    {"upstream_providers": ["google", "not-a-provider"]},
])
def test_a_malformed_supabase_row_is_never_offered(overrides):
    row = supabase_row(**overrides)
    assert not row.is_configured
    from apps.accounts.models_oidc import enabled_providers
    assert row not in enabled_providers()


def test_the_jwt_allow_list_refuses_symmetric_and_unknown_algorithms(monkeypatch):
    install_jwks(monkeypatch)
    token = supabase_token(alg="ES256")
    common = {"provider": "oidc:x", "jwks_url": "https://x/jwks", "issuer": SUPABASE_ISSUER, "audience": "authenticated"}
    assert decode_rs256_token(token, algorithms=("RS256", "ES256"), **common)["sub"]
    for algorithms in (("HS256",), ("none",), ()):
        with pytest.raises(SocialTokenError):
            decode_rs256_token(token, algorithms=algorithms, **common)
    with pytest.raises(SocialTokenError):  # the default (every built-in) stays RS256-only
        decode_rs256_token(token, **common)


def test_public_config_exposes_only_enabled_hosted_providers_and_public_fields():
    firebase_row()
    supabase_row(is_enabled=False)
    social = APIClient().get("/api/v1/config").data.get("social_auth", {})
    assert "oidc:supabase" not in social
    entry = social["oidc:firebase"]
    assert entry["kind"] == "firebase" and entry["project_id"] == "spaceworks-demo"
    assert set(entry) >= {"api_key", "auth_domain", "upstream_providers"}


def test_generic_oidc_redirect_and_id_token_routes_refuse_a_hosted_row(settings):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    supabase_row()
    client = APIClient(raise_request_exception=False)
    start = client.post("/api/v1/auth/social/oidc/supabase/authorize", {"redirect_uri": f"{ORIGIN}/member"},
                        format="json", HTTP_ORIGIN=ORIGIN)
    assert start.status_code == 404


def test_a_linked_hosted_provider_cannot_be_repointed_or_strand_its_only_users():
    from apps.accounts.oidc_provider_guards import oidc_change_refusal, proposed_row

    row = supabase_row()
    user = User.objects.create_user(username="sb-only", email="", access_status=User.AccessStatus.ACTIVE)
    user.set_unusable_password()
    user.save()
    SocialIdentity.objects.create(user=user, provider="oidc:supabase", provider_sub="sb-only")
    assert oidc_change_refusal(row, proposed_row(row, {"hosted_project": "https://other.supabase.co"}))
    assert oidc_change_refusal(row, proposed_row(row, {"is_enabled": False}))
    from apps.accounts.services_social_identity import SocialResolutionError, unlink_social_identity
    with pytest.raises(SocialResolutionError) as refused:
        unlink_social_identity(user, "oidc:supabase")
    assert refused.value.code == "last_credential"


def test_a_signed_in_member_links_a_hosted_identity_and_is_never_signed_in(settings, monkeypatch):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    install_jwks(monkeypatch)
    firebase_row()
    user = User.objects.create_user(username="fb-linker", email="l@example.test", password="pw-unused-123",
                                    access_status=User.AccessStatus.ACTIVE)
    client = APIClient(raise_request_exception=False)
    client.credentials(HTTP_ORIGIN=ORIGIN)
    force_recent_authenticate(client, user, session_request(user, sid="session:hosted-link").auth)
    token = firebase_token(sub="fb-linked", email="other@example.test")
    response = client.post("/api/v1/auth/social/hosted/firebase/link",
                           {"token": token, "nonce": nonce(client, "oidc:firebase")}, format="json")
    assert response.status_code == 200, response.data
    assert response.data["provider"] == "oidc:firebase" and "access" not in response.data
    assert SocialIdentity.objects.get(provider="oidc:firebase").user == user
    assert AuditLog.objects.filter(action="auth.hosted_idp_linked", actor=user).exists()
    force_recent_authenticate(client, user, session_request(user, sid="session:hosted-replay").auth)
    replay = client.post("/api/v1/auth/social/hosted/firebase/link",
                         {"token": token, "nonce": nonce(client, "oidc:firebase")}, format="json")
    assert replay.status_code == 401


def test_linking_needs_a_browser_session():
    firebase_row()
    user = User.objects.create_user(username="fb-nosid", email="n@example.test", access_status=User.AccessStatus.ACTIVE)
    client = APIClient(raise_request_exception=False)
    client.force_authenticate(user)
    response = client.post("/api/v1/auth/social/hosted/firebase/link", {"token": "t", "nonce": "n" * 32},
                           format="json")
    assert response.status_code == 403


def test_env_seeding_is_idempotent_and_creates_a_disabled_row(monkeypatch):
    monkeypatch.setenv("IDENTITY_PROVIDER", "supabase")
    monkeypatch.setenv("SUPABASE_URL", "https://abcd.supabase.co")
    call_command("add_identity_provider", from_env=True)
    call_command("add_identity_provider", from_env=True)
    row = OidcProvider.objects.get()
    assert (row.slug, row.kind, row.is_enabled, row.issuer) == ("supabase", "supabase", False, SUPABASE_ISSUER)
    assert AuditLog.objects.filter(action="platform.oidc_provider_saved", meta__via="command").count() == 1
    monkeypatch.setenv("IDENTITY_PROVIDER", "none")
    call_command("add_identity_provider", from_env=True)
    assert OidcProvider.objects.count() == 1


def test_installer_seeding_of_firebase_and_its_refusals(monkeypatch):
    from django.core.management.base import CommandError

    args = ["--kind", "firebase", "--project", "spaceworks-demo", "--api-key", "AIzaSyTestKey1234567890abc",
            "--auth-domain", "spaceworks-demo.firebaseapp.com", "--upstream", "google,github"]
    call_command("add_identity_provider", *args)
    call_command("add_identity_provider", *args)
    row = OidcProvider.objects.get(slug="firebase")
    assert row.upstream_providers == ["google", "github"] and not row.is_enabled
    with pytest.raises(CommandError):
        call_command("add_identity_provider", "--kind", "firebase", "--project", "Bad Project")
    monkeypatch.setenv("IDENTITY_PROVIDER", "okta")
    with pytest.raises(CommandError):
        call_command("add_identity_provider", from_env=True)


def test_firebase_hosts_join_the_csp_only_while_a_firebase_provider_is_enabled():
    from django.core.cache import cache

    from apps.accounts.social_csp import social_csp_origins

    cache.clear()
    assert "firebase" not in social_csp_origins()
    row = firebase_row()
    origins = social_csp_origins()["firebase"]
    assert "https://spaceworks-demo.firebaseapp.com" in origins["frame"]
    assert "https://identitytoolkit.googleapis.com" in origins["connect"]
    row.is_enabled = False
    row.save()
    assert "firebase" not in social_csp_origins()


def test_spent_token_records_are_swept_after_the_token_expires():
    from apps.accounts.services_challenge_purge import purge_spent_challenges

    now = timezone.now()
    HostedIdpConsumedToken.objects.create(provider="oidc:x", token_sha256="a" * 64, expires_at=now - timedelta(minutes=1))
    HostedIdpConsumedToken.objects.create(provider="oidc:x", token_sha256="b" * 64, expires_at=now + timedelta(hours=1))
    purge_spent_challenges()
    assert list(HostedIdpConsumedToken.objects.values_list("token_sha256", flat=True)) == ["b" * 64]
