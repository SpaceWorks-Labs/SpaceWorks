"""Independent security review of Supabase/Firebase sign-in (decision 949). See
handover/reports/codex/SECURITY-REVIEW-HOSTED-IDP.md. All four findings are fixed; the former xfail markers are gone.
"""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec, utils

from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
from apps.accounts.models_social import SocialIdentity
from tests.accounts.hosted_idp_helpers import (
    EC_KEY, ORIGIN, browser, exchange, firebase_row, firebase_token, install_jwks, sign, supabase_row,
    supabase_token,
)

pytestmark = pytest.mark.django_db
P256_ORDER = int("FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551", 16)


@pytest.fixture(autouse=True)
def _origin_and_keys(settings, monkeypatch):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    install_jwks(monkeypatch)


def _high_s_variant(token):
    """Same header and payload, signature (r, n-s): ECDSA verifies both, the bytes differ."""
    head, payload, sig = token.split(".")
    raw = jwt.utils.base64url_decode(sig.encode())
    r, s = int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
    mauled = r.to_bytes(32, "big") + (P256_ORDER - s).to_bytes(32, "big")
    return f"{head}.{payload}.{jwt.utils.base64url_encode(mauled).decode()}"


def test_es256_signature_malleability_cannot_replay_a_spent_token():
    supabase_row()
    token = supabase_token(alg="ES256", sub="sb-replay")
    twin = _high_s_variant(token)
    assert twin != token
    # prerequisite: the mauled twin is a cryptographically valid token for the same claims
    jwt.decode(twin, EC_KEY.public_key(), algorithms=["ES256"], audience="authenticated",
               issuer="https://abcd.supabase.co/auth/v1")
    assert exchange(browser(), "supabase", token).status_code == 200
    replay = exchange(browser(), "supabase", twin)  # fresh nonce, same login, other signature bytes
    assert replay.status_code == 401
    assert HostedIdpConsumedToken.objects.count() == 1


def test_the_same_token_twice_is_refused():
    supabase_row()
    token = supabase_token(sub="sb-twice")
    assert exchange(browser(), "supabase", token).status_code == 200
    assert exchange(browser(), "supabase", token).status_code == 401


@pytest.mark.parametrize("make", [
    lambda: supabase_token(alg="HS256"), lambda: supabase_token(alg="none"),
    lambda: supabase_token(role="anon"), lambda: supabase_token(role="service_role"),
    lambda: supabase_token(is_anonymous=True), lambda: supabase_token(aud="other"),
    lambda: supabase_token(iss="https://evil.supabase.co/auth/v1"),
    lambda: supabase_token(nbf=int(time.time()) + 3600), lambda: supabase_token(age=3600),
    lambda: supabase_token(iat=int(time.time()) + 3600),
])
def test_forged_stale_or_wrong_supabase_tokens_are_refused(make):
    supabase_row()
    assert exchange(browser(), "supabase", make()).status_code == 401
    assert not SocialIdentity.objects.exists()


def test_kid_and_algorithm_confusion_are_refused():
    supabase_row()
    rsa_kid_with_es_alg = jwt.encode({"iss": "https://abcd.supabase.co/auth/v1", "aud": "authenticated", "sub": "x",
                                      "role": "authenticated", "iat": int(time.time()), "exp": int(time.time()) + 60},
                                     EC_KEY, algorithm="ES256", headers={"kid": "rsa-1"})
    assert exchange(browser(), "supabase", rsa_kid_with_es_alg).status_code == 401
    jku = sign({"sub": "x"}, "RS256")
    assert exchange(browser(), "supabase", jku).status_code == 401


def test_firebase_needs_auth_time_and_refuses_anonymous_and_wrong_project():
    firebase_row()
    now = int(time.time())
    base = {"iat": now, "exp": now + 60}
    for extra in ({"auth_time": now - 3600}, {"aud": "another-project"},
                  {"firebase": {"sign_in_provider": "anonymous"}}):
        assert exchange(browser(), "firebase", firebase_token(**extra)).status_code == 401, (extra, base)


def test_unverified_or_metadata_verified_email_never_takes_over_an_account():
    from apps.accounts.models import User
    from django.utils import timezone
    victim = User.objects.create_user(username="victim", email="victim@example.test", password="x" * 14)
    victim.email_verified_at = timezone.now()
    victim.save()
    supabase_row()
    spoof = supabase_token(email="victim@example.test", user_metadata={"email_verified": True})
    assert exchange(browser(), "supabase", spoof).status_code == 409
    assert not SocialIdentity.objects.filter(user=victim).exists()


def test_superadmin_email_is_not_auto_linked_by_an_unverified_hosted_email():
    from apps.accounts.models import User
    from django.utils import timezone
    boss = User.objects.create_superuser(username="boss", email="boss@example.test", password="x" * 14)
    boss.email_verified_at = timezone.now()
    boss.save()
    supabase_row()
    response = exchange(browser(), "supabase", supabase_token(email="boss@example.test"))
    # 409 (a person with that email) or a brand-new separate account (platform accounts are not matchable):
    # either way the hosted identity must never be attached to the superadmin.
    assert response.status_code in (200, 409)
    assert response.status_code == 409 or response.data["outcome"] == "created"
    assert not SocialIdentity.objects.filter(user=boss).exists()


def test_hosted_project_cannot_point_the_jwks_fetch_at_an_internal_port():
    for project in ("https://db.internal.example.com:5432", "https://metadata.local"):
        assert not supabase_row(slug=f"s{abs(hash(project)) % 9999}", hosted_project=project).is_configured


@pytest.mark.parametrize("project", ["https://abcd.supabase.co:8443", "https://10.0.0.5", "https://db.corp"])
def test_supabase_project_refuses_ports_ip_literals_and_internal_suffixes(project):
    assert not supabase_row(slug="x" + str(abs(hash(project)) % 9999), hosted_project=project).is_configured


def test_jwks_fetch_refuses_private_loopback_and_link_local_resolution(monkeypatch):
    import socket

    from apps.accounts.hosted_idp_config import assert_public_jwks_host
    from apps.accounts.social_jwt import SocialProviderUnavailable

    def resolves(addr):
        monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", (addr, 443))])
    for addr in ("10.1.2.3", "127.0.0.1", "169.254.169.254", "192.168.0.9"):
        resolves(addr)
        with pytest.raises(SocialProviderUnavailable):
            assert_public_jwks_host("https://abcd.supabase.co/auth/v1/.well-known/jwks.json")
    resolves("93.184.216.34")
    assert_public_jwks_host("https://abcd.supabase.co/auth/v1/.well-known/jwks.json")
    with pytest.raises(SocialProviderUnavailable):
        assert_public_jwks_host("http://abcd.supabase.co/jwks")


def test_supabase_amr_sign_in_time_must_be_fresh_when_present():
    supabase_row()
    now = int(time.time())
    stale = supabase_token(sub="amr-old", amr=[{"method": "oauth", "timestamp": now - 3600}])
    assert exchange(browser(), "supabase", stale).status_code == 401
    for bad in ([], "oauth", [{"method": "oauth"}], [{"method": "oauth", "timestamp": True}]):
        assert exchange(browser(), "supabase", supabase_token(sub="amr-bad", amr=bad)).status_code == 401, bad
    fresh = supabase_token(sub="amr-ok", amr=[{"method": "password", "timestamp": now - 3600},
                                              {"method": "totp", "timestamp": now - 5}])
    assert exchange(browser(), "supabase", fresh).status_code == 200
    assert exchange(browser(), "supabase", supabase_token(sub="amr-none")).status_code == 200

