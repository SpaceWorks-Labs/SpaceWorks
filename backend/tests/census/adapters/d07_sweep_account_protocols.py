"""Credential fixtures for sign-in, recovery and linking in the D07 role matrix."""
from datetime import timedelta
from io import BytesIO
import json
from unittest.mock import patch

from tests.census.inventory_census_D07 import answer, send


DEVICE_SIGN_INS = frozenset({"device-login", "device-passkey-login", "social-github-device"})
ACCOUNT_PROTOCOLS = DEVICE_SIGN_INS | {"auth-reset-password", "social-nonce", "social-providers"}
NONCE_FIELDS = ("nonce", "expires_in")


def is_account_protocol(op):
    return op.method == "POST" and op.bare_name in ACCOUNT_PROTOCOLS


def _require(op, response, *fields):
    from tests.census.assertions_census_D07 import require_success
    return require_success(op, response, (200, None, fields)).data


def _nonce_body(transport):
    # 1290 sweep: bind the nonce to the browser origin or the caller's actual native grant; backend/apps/accounts/social_nonces.py:123-157
    return {"provider": "google", "surface": "member", "delivery": "web" if transport == "browser" else "device",
            "client_platform": "web" if transport == "browser" else "android"}


def social_nonce(op, client, actor, transport):
    # 1290 sweep: confirm the returned nonce corresponds to the stored, unspent credential; backend/apps/accounts/views_social_login.py:75-86 and social_nonces.py:146-157
    from apps.accounts.models_social import SocialLoginNonce
    from apps.accounts.social_nonces import nonce_digest

    data = _require(op, send(client, op, body=_nonce_body(transport)), *NONCE_FIELDS)
    row = SocialLoginNonce.objects.get(nonce_digest=nonce_digest(data["nonce"]))
    assert (row.provider, row.surface, row.consumed_at) == ("google", "member", None)
    if transport == "browser":
        assert (row.delivery, row.origin, row.device_grant_id) == ("web", "http://localhost:5000", None)
    else:
        assert (row.delivery, row.origin, row.device_grant.user_id) == ("device", "", actor.pk)


def signed_google_provider(settings):
    # 1290 sweep: sign a local token and replace only Google's JWKS HTTP reply; backend/apps/accounts/social_google.py:9-23 and social_jwt.py:33-62,88-127
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from tests.accounts.test_social_auth import configure_google

    configured = configure_google()
    settings.SOCIAL_GOOGLE_JWKS_URL = "https://d07-identity.example.test/jwks"
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    kid = "d07-role-census"
    jwk = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private.public_key())), "kid": kid}
    payload = json.dumps({"keys": [jwk]}).encode()

    def jwks(url, **kwargs):
        from types import SimpleNamespace
        assert url == settings.SOCIAL_GOOGLE_JWKS_URL
        return SimpleNamespace(status_code=200, headers={"Content-Length": str(len(payload))}, raw=BytesIO(payload),
                               close=lambda: None)

    return private, kid, configured, patch("apps.accounts.social_jwt.requests.get", side_effect=jwks)


def link_google(op, client, actor, transport, provider):
    # 1290 sweep: redeem a real one-time nonce with a signed identity for the authenticated account; backend/apps/accounts/views_social_identities.py:53-101
    import jwt
    from django.utils import timezone
    from apps.accounts.models_social import SocialIdentity
    from tests.accounts.test_social_auth import NONCE_URL

    body = _nonce_body(transport)
    response = client.post(NONCE_URL, body, format="json")
    nonce = _require(op, response, *NONCE_FIELDS)["nonce"]
    private, kid, configured, jwks = provider
    platform = body["client_platform"]
    subject = f"d07-google-{actor.pk}"
    now = timezone.now()
    token = jwt.encode({"iss": "https://accounts.google.com", "aud": configured.client_id("google", platform),
                        "sub": subject, "iat": now, "exp": now + timedelta(minutes=5), "nonce": nonce,
                        "email": actor.email, "email_verified": True}, private, algorithm="RS256", headers={"kid": kid})
    with jwks:
        result = _require(op, send(client, op, body={"provider": "google", "nonce": nonce,
            "id_token": token, "client_platform": platform}), "provider", "created_at", "updated_at")
    assert result["provider"] == "google"
    assert SocialIdentity.objects.get(provider="google", provider_sub=subject).user_id == actor.pk


def reset_password(op, client, actor):
    # 1290 sweep: present the account's own valid legacy link and verify the stored password change; backend/apps/accounts/views_password.py:201-252
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    password = "D07-Census recovery password 848!"
    payload = {"uid": urlsafe_base64_encode(force_bytes(actor.pk)), "token": default_token_generator.make_token(actor),
               "new_password": password}
    _require(op, send(client, op, body=payload), "detail")
    assert type(actor).objects.get(pk=actor.pk).check_password(password)


def native_deployment(settings, *, github):
    # 1290 sweep: use a configured test app and the attestation provider's local reply; backend/apps/accounts/attestation_apple.py:12-57
    from tests.accounts.test_native_github_0120 import BASE, attestation_echo
    from tests.accounts.test_social_first_grant import configure_native_social

    settings.PUBLIC_APP_BASE_URL = BASE
    settings.PLATFORM_DOMAIN_SUFFIX = ""
    configure_native_social(settings)
    if github:
        from cryptography.fernet import Fernet
        from apps.accounts.models_social import PlatformSocialAuthSettings
        settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
        row = PlatformSocialAuthSettings.load()
        row.github_client_id = "d07-github-client"
        row.set_github_client_secret("d07-github-provider-secret")
        row.save()
    return patch("apps.accounts.attestation_apple.requests.post", side_effect=attestation_echo)


def _require_device_login(op, response, actor, *, mfa=False):
    # 1290 sweep: require an account-bound MFA challenge for enrolled staff and a real member grant on completed sign-in; backend/apps/accounts/services_device_login.py:80-105 and views_device_passkey.py:121-138
    from apps.accounts.models import DeviceGrant
    from apps.accounts.models_mfa import MFAChallenge
    from apps.accounts.mfa_challenges import digest

    if mfa:
        data = _require(op, response, "mfa_required", "enrollment_required", "challenge", "expires_in")
        assert data["mfa_required"] is True and not {"access", "refresh", "device_grant"} & data.keys()
        assert MFAChallenge.objects.get(token_digest=digest(data["challenge"])).user_id == actor.pk
        return
    data = _require(op, response, "access", "refresh", "device_grant", "user")
    assert data["access"] and data["refresh"] and data["user"]["id"] == actor.pk
    assert DeviceGrant.objects.get(pk=data["device_grant"]["id"], authority="member").user_id == actor.pk


def device_password(op, actor, *, staff):
    # 1290 sweep: use the real password and fresh attestation challenge for this role's person; backend/apps/accounts/views_device.py:111-141
    from rest_framework.test import APIClient
    from tests.accounts.test_social_first_grant import APP_ID, issue_challenge

    password = "D07 native login passphrase 750!"
    actor.set_password(password)
    actor.save(update_fields=["password"])
    client = APIClient()
    challenge = issue_challenge(client)
    response = send(client, op, body={"username": actor.username, "password": password, "platform": "apple",
        "app_id": APP_ID, "environment": "development", "challenge": challenge, "attestation": {"assertion": "opaque"}})
    _require_device_login(op, response, actor, mfa=staff)


def device_passkey(op, actor):
    # 1290 sweep: sign the actual WebAuthn challenge with the software authenticator; backend/apps/accounts/views_device_passkey.py:102-139
    from rest_framework_simplejwt.tokens import AccessToken
    from tests.accounts.passkey_helpers import SoftAuthenticator
    from tests.accounts.test_native_passkeys_0120 import BASE, RP_ID, native_sign_in, stored

    authenticator = SoftAuthenticator(origin=BASE, rp_id=RP_ID)
    stored(actor, authenticator)
    response, _body = native_sign_in(authenticator)
    _require_device_login(op, response, actor)
    assert AccessToken(response.data["access"])["mfa_method"] == "passkey"


def device_github(op, actor, *, staff):
    # 1290 sweep: exchange a real device-bound PKCE state and run the product's GitHub identity parsing; backend/apps/accounts/views_github_native.py:103-137 and github_http.py:24-66
    from apps.accounts.models_social import SocialIdentity
    from tests.accounts.test_native_github_0120 import REDIRECT, exchange, first_grant

    SocialIdentity.objects.create(user=actor, provider="github", provider_sub=str(actor.pk))
    challenge, verifier, started = first_grant()

    def provider(method, url, *, headers, data=None):
        if (method, url) == ("post", "https://github.com/login/oauth/access_token"):
            assert (data["redirect_uri"], data["code_verifier"]) == (REDIRECT, verifier)
            return {"access_token": "d07-provider-token"}
        assert headers["Authorization"] == "Bearer d07-provider-token"
        if (method, url) == ("get", "https://api.github.com/user"):
            return {"id": actor.pk, "name": actor.display_name}
        assert (method, url) == ("get", "https://api.github.com/user/emails")
        return [{"email": actor.email, "primary": True, "verified": True}]

    with patch("apps.accounts.github_http._json_request", side_effect=provider):
        response = exchange(started, verifier=verifier, challenge=challenge)
    _require_device_login(op, response, actor, mfa=staff)


def assert_account_protocol(op, world, clients, settings, transport, refused_request):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from django.core.cache import cache
    from django.db import transaction
    from apps.makerspaces.role_catalog import ROLE_CATALOG
    from tests.accounts.test_native_passkeys_0120 import phone
    from tests.accounts.test_social_auth import configure_google
    from tests.census.assertions_census_D07 import rollback_block

    name = op.bare_name
    # 1290 sweep: prove the browser transport refusal for every role before supplying native credentials; backend/apps/accounts/views_device.py:41-46,111-115 and views_github_native.py:103-106
    if name in DEVICE_SIGN_INS and transport == "browser":
        prepared = SimpleNamespace(operation=op, bindings={}, body={})
        for role in ROLE_CATALOG:
            assert answer(refused_request(clients[role.slug], prepared)) == (403, "permission_denied")
        return

    provider = signed_google_provider(settings) if name == "social-providers" else None
    if name == "social-nonce":
        configure_google()
    io = native_deployment(settings, github=name == "social-github-device") if name in DEVICE_SIGN_INS else nullcontext()
    with io:
        for role in ROLE_CATALOG:
            client, actor = clients[role.slug], world.actors[role.slug]
            cache.clear()
            with rollback_block():
                actor = type(actor).objects.get(pk=actor.pk)
                # The refetch drops the in-memory MFA proof; an enrolled staff account must present its factor to mint a native
                # session (the pattern of tests/api_r2/test_native_payments_0120.py), else the token mint refuses it.
                from apps.accounts.mfa_policy import credential as mfa_credential
                if mfa_credential(actor) is not None:
                    actor._mfa_verified_version, actor._mfa_method = str(mfa_credential(actor).version), "totp"
                # 1290 sweep: a tenant-selected session is refused; personal account settings use the same person's member grant with recent reauth; backend/apps/accounts/authentication_device.py:66-79 and backend/apps/makerspaces/origin_scope.py:117-135
                if transport == "native" and name not in DEVICE_SIGN_INS:
                    selected = SimpleNamespace(operation=op, bindings={}, body={})
                    assert answer(refused_request(client, selected)) == (403, "permission_denied")
                    client, _grant = phone(actor, platform="android")
                if name == "social-nonce":
                    social_nonce(op, client, actor, transport)
                elif name == "social-providers":
                    link_google(op, client, actor, transport, provider)
                elif name == "auth-reset-password":
                    reset_password(op, client, actor)
                elif name == "device-login":
                    device_password(op, actor, staff=role.slug != "member")
                elif name == "device-passkey-login":
                    device_passkey(op, actor)
                else:
                    device_github(op, actor, staff=role.slug != "member")
                transaction.set_rollback(True)
