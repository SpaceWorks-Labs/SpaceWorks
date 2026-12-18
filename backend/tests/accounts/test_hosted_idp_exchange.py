"""POST /auth/social/hosted/<slug>/exchange: Supabase Auth and Firebase Auth sign-in (decision 949).

External behaviour only: real signed tokens, the real nonce endpoint, the real identity resolution.
"""

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
from apps.accounts.models_social import SocialIdentity, SocialLoginNonce
from apps.audit.models import AuditLog
from tests.accounts.hosted_idp_helpers import (
    ORIGIN, browser, exchange, firebase_row, firebase_token, install_jwks, nonce, supabase_row, supabase_token,
)

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _origin_and_keys(settings, monkeypatch):
    settings.CORS_ALLOWED_ORIGINS = [ORIGIN]
    install_jwks(monkeypatch)


@pytest.mark.parametrize("alg", ["RS256", "ES256"])
def test_a_supabase_token_signs_a_new_member_in(alg):
    supabase_row()
    response = exchange(browser(), "supabase", supabase_token(alg=alg, sub=f"sb-{alg}"))
    assert response.status_code == 200, response.data
    assert response.data["outcome"] == "created" and response.data["access"]
    identity = SocialIdentity.objects.get(provider="oidc:supabase", provider_sub=f"sb-{alg}")
    # Supabase sent no trusted email_verified claim, so the new account does not inherit the address.
    assert identity.user.email == "" and identity.user.email_verified_at is None
    row = AuditLog.objects.get(action="auth.hosted_idp_login", actor=identity.user)
    assert row.meta["provider"] == "oidc:supabase" and row.meta["kind"] == "supabase"
    assert row.meta["outcome"] == "created" and "sb-" not in str(row.meta)


def test_a_firebase_token_signs_a_member_in_and_keeps_its_verified_email():
    firebase_row()
    response = exchange(browser(), "firebase", firebase_token(sub="fb-1", email="fb@example.test"))
    assert response.status_code == 200, response.data
    user = SocialIdentity.objects.get(provider="oidc:firebase", provider_sub="fb-1").user
    assert user.email == "fb@example.test" and user.email_verified_at is not None
    assert AuditLog.objects.filter(action="auth.hosted_idp_login", actor=user).count() == 1


def test_an_existing_link_signs_the_same_member_in():
    supabase_row()
    user = User.objects.create_user(username="sb-linked", email="sb-linked@example.test",
                                    access_status=User.AccessStatus.ACTIVE)
    SocialIdentity.objects.create(user=user, provider="oidc:supabase", provider_sub="sb-linked")
    response = exchange(browser(), "supabase", supabase_token(sub="sb-linked"))
    assert response.status_code == 200, response.data
    assert (response.data["outcome"], response.data["user"]["username"]) == ("existing", "sb-linked")


def test_existing_hosted_identity_prelocks_verified_email_imports():
    from apps.makerspaces.models import Makerspace, PendingImportedMembership
    from tests.lock_order_tracker import track_lock_order
    from tests.return_helpers import make_space

    supabase_row()
    space = make_space("hosted-pending-import")
    user = User.objects.create_user(username="hosted-import", email="hosted-import@example.test",
        email_verified_at=timezone.now(), access_status=User.AccessStatus.ACTIVE)
    SocialIdentity.objects.create(user=user, provider="oidc:supabase", provider_sub="hosted-import")
    pending = PendingImportedMembership.objects.create(makerspace=space, email=user.email.upper(),
        source_membership_id="hosted-import", archived_role_label="Space Manager", created_at=timezone.now())
    with track_lock_order(extra_levels={User._meta.db_table: 4}) as traces:
        response = exchange(browser(), "supabase", supabase_token(sub="hosted-import"))
    assert (response.status_code, response.data["outcome"]) == (200, "existing")
    assert any(trace[:2] == [(2, Makerspace._meta.db_table), (4, User._meta.db_table)] for trace in traces)
    pending.refresh_from_db()
    membership = pending.adopted_membership
    assert (membership.makerspace_id, membership.user_id, membership.assigned_role.slug) == (space.pk, user.pk, "member")


@pytest.mark.parametrize("make,slug", [
    (lambda: supabase_token(iss="https://other.supabase.co/auth/v1"), "supabase"),
    (lambda: supabase_token(aud="anon"), "supabase"),
    (lambda: supabase_token(alg="HS256"), "supabase"),
    (lambda: supabase_token(alg="none"), "supabase"),
    (lambda: supabase_token(age=3700), "supabase"),  # expired
    (lambda: supabase_token(age=600), "supabase"),  # still valid, but issued 10 minutes ago
    (lambda: supabase_token(role="anon"), "supabase"),
    (lambda: supabase_token(is_anonymous=True), "supabase"),
    (lambda: firebase_token(iss="https://securetoken.google.com/someone-else"), "firebase"),
    (lambda: firebase_token(aud="someone-else"), "firebase"),
    (lambda: firebase_token(auth_time=1), "firebase"),  # fresh token, stale sign-in
    (lambda: firebase_token(firebase={"sign_in_provider": "anonymous"}), "firebase"),
])
def test_wrong_issuer_audience_algorithm_or_stale_tokens_are_refused(make, slug):
    supabase_row()
    firebase_row()
    response = exchange(browser(), slug, make())
    assert (response.status_code, response.data["code"]) == (401, "social_invalid")
    assert not SocialIdentity.objects.exists()
    assert AuditLog.objects.filter(action="auth.social_login_failed", meta__provider=f"oidc:{slug}").exists()


def test_firebase_refuses_an_es256_token_supabase_accepts():
    firebase_row()
    from tests.accounts.hosted_idp_helpers import FIREBASE_ISSUER, FIREBASE_PROJECT, sign
    import time
    now = int(time.time())
    token = sign({"iss": FIREBASE_ISSUER, "aud": FIREBASE_PROJECT, "sub": "fb-es", "iat": now,
                  "auth_time": now, "exp": now + 600}, "ES256")
    assert exchange(browser(), "firebase", token).status_code == 401


def test_a_replayed_token_is_refused_even_with_a_fresh_nonce():
    supabase_row()
    client = browser()
    token = supabase_token(sub="sb-replay")
    assert exchange(client, "supabase", token).status_code == 200
    replay = exchange(client, "supabase", token)
    assert (replay.status_code, replay.data["code"]) == (401, "social_invalid")
    assert HostedIdpConsumedToken.objects.count() == 1
    assert AuditLog.objects.filter(action="auth.social_login_failed", meta__reason="token_replayed").exists()
    # A 2048-bit signature leaves 4 spare bits in its last base64url character: flipping one re-spells
    # the same signature. The ledger hashes decoded bytes, so the re-spelled copy is still a replay.
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    head, body, signature = token.split(".")
    respelled = f"{head}.{body}.{signature[:-1]}{alphabet[alphabet.index(signature[-1]) ^ 1]}"
    assert respelled != token
    assert exchange(client, "supabase", respelled).status_code == 401
    assert HostedIdpConsumedToken.objects.count() == 1


def test_a_missing_or_burned_nonce_is_refused():
    supabase_row()
    client = browser()
    missing = client.post("/api/v1/auth/social/hosted/supabase/exchange", {"token": supabase_token()}, format="json")
    assert missing.status_code == 400
    raw = nonce(client, "oidc:supabase")
    assert exchange(client, "supabase", supabase_token(sub="sb-a"), raw).status_code == 200
    burned = exchange(client, "supabase", supabase_token(sub="sb-b"), raw)
    assert (burned.status_code, burned.data["code"]) == (401, "social_invalid")
    assert not SocialIdentity.objects.filter(provider_sub="sb-b").exists()


def test_a_nonce_from_another_origin_is_refused():
    supabase_row()
    raw = nonce(browser(), "oidc:supabase")
    other = browser()
    other.credentials(HTTP_ORIGIN="https://evil.example.test")
    assert exchange(other, "supabase", supabase_token(), raw).status_code in (401, 403)
    assert not SocialIdentity.objects.exists()


@pytest.mark.parametrize("claims", [{}, {"user_metadata": {"email_verified": True}}, {"email_verified": "true"}])
def test_an_unverified_email_never_auto_links(claims):
    supabase_row()
    User.objects.create_user(username="victim", email="victim@example.test", email_verified_at=timezone.now(),
                             access_status=User.AccessStatus.ACTIVE, password="pw-unused-123")
    response = exchange(browser(), "supabase", supabase_token(sub="sb-attacker", email="victim@example.test", **claims))
    assert (response.status_code, response.data["code"]) == (409, "account_link_required")
    assert not SocialIdentity.objects.exists()


def test_a_verified_email_auto_links_when_the_provider_allows_it():
    firebase_row()
    user = User.objects.create_user(username="fb-owner", email="owner@example.test", email_verified_at=timezone.now(),
                                    access_status=User.AccessStatus.ACTIVE, password="pw-unused-123")
    response = exchange(browser(), "firebase", firebase_token(sub="fb-owner", email="owner@example.test"))
    assert (response.status_code, response.data["outcome"]) == (200, "auto_linked")
    assert SocialIdentity.objects.get(provider="oidc:firebase").user == user


def test_a_disabled_provider_and_the_social_switch_are_refused_before_the_nonce_burns(monkeypatch):
    row = supabase_row()
    client = browser()
    raw = nonce(client, "oidc:supabase")
    monkeypatch.setattr("apps.accounts.views_hosted_idp.social_login_enabled", lambda: False)
    off = exchange(client, "supabase", supabase_token(), raw)
    assert (off.status_code, off.data["code"]) == (404, "social_unavailable")
    assert SocialLoginNonce.objects.get(provider="oidc:supabase").consumed_at is None
    monkeypatch.undo()
    row.is_enabled = False
    row.save()
    disabled = exchange(client, "supabase", supabase_token(), raw)
    assert (disabled.status_code, disabled.data["code"]) == (404, "social_unavailable")


def test_a_generic_oidc_slug_is_not_a_hosted_exchange():
    from tests.accounts.oidc_browser_helpers import make_provider

    make_provider(slug="campus")
    response = browser().post("/api/v1/auth/social/hosted/campus/exchange",
                              {"token": "t", "nonce": "n" * 32}, format="json")
    assert (response.status_code, response.data["code"]) == (404, "social_unavailable")


def test_the_staff_surface_is_refused():
    supabase_row()
    response = exchange(browser(), "supabase", supabase_token(), surface="staff")
    assert (response.status_code, response.data["code"]) == (403, "social_invalid")


def test_a_restricted_or_retired_account_is_refused():
    supabase_row()
    user = User.objects.create_user(username="sb-retired", email="r@example.test",
                                    access_status=User.AccessStatus.ACTIVE)
    User.objects.filter(pk=user.pk).update(is_active=False)
    SocialIdentity.objects.create(user=user, provider="oidc:supabase", provider_sub="sb-retired")
    response = exchange(browser(), "supabase", supabase_token(sub="sb-retired"))
    assert response.status_code == 403
    assert not HostedIdpConsumedToken.objects.exists()  # rolled back with the refused sign-in
