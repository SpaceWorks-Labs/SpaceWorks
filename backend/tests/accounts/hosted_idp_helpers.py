"""Real-crypto fixtures for the Supabase/Firebase sign-in tests (decision 949)."""

import base64
import json
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from rest_framework.test import APIClient

from apps.accounts.models_oidc import OidcProvider

ORIGIN = "https://member.example.test"
SUPABASE_URL = "https://abcd.supabase.co"
SUPABASE_ISSUER = f"{SUPABASE_URL}/auth/v1"
FIREBASE_PROJECT = "spaceworks-demo"
FIREBASE_ISSUER = f"https://securetoken.google.com/{FIREBASE_PROJECT}"

RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
EC_KEY = ec.generate_private_key(ec.SECP256R1())


def jwks():
    rsa_jwk = jwt.algorithms.RSAAlgorithm.to_jwk(RSA_KEY.public_key(), as_dict=True)
    ec_jwk = jwt.algorithms.ECAlgorithm.to_jwk(EC_KEY.public_key(), as_dict=True)
    return [{**rsa_jwk, "kid": "rsa-1", "alg": "RS256", "use": "sig"},
            {**ec_jwk, "kid": "ec-1", "alg": "ES256", "use": "sig"}]


def install_jwks(monkeypatch):
    monkeypatch.setattr("apps.accounts.social_jwt._fetch_jwks", lambda provider, url, *, refresh: jwks())
    # No real DNS in tests; the guard itself is covered in test_security_review_hosted_idp.
    monkeypatch.setattr("apps.accounts.social_hosted_idp.assert_public_jwks_host", lambda url: None)


def supabase_row(**overrides):
    values = {"slug": "supabase", "display_name": "Supabase", "kind": "supabase",
              "hosted_project": SUPABASE_URL, "upstream_providers": ["google", "github"]}
    values.update(overrides)
    return OidcProvider.objects.create(**values)


def firebase_row(**overrides):
    values = {"slug": "firebase", "display_name": "Firebase", "kind": "firebase",
              "hosted_project": FIREBASE_PROJECT, "firebase_api_key": "AIzaSyTestKey1234567890abc",
              "firebase_auth_domain": "spaceworks-demo.firebaseapp.com", "upstream_providers": ["google"]}
    values.update(overrides)
    return OidcProvider.objects.create(**values)


def supabase_token(*, alg="RS256", sub="sb-user-1", email="member@example.test", age=0, **claims):
    now = int(time.time()) - age
    payload = {"iss": SUPABASE_ISSUER, "aud": "authenticated", "sub": sub, "email": email,
               "role": "authenticated", "iat": now, "exp": now + 3600, **claims}
    return sign(payload, alg)


def firebase_token(*, sub="fb-user-1", email="member@example.test", age=0, **claims):
    now = int(time.time()) - age
    payload = {"iss": FIREBASE_ISSUER, "aud": FIREBASE_PROJECT, "sub": sub, "email": email,
               "email_verified": True, "iat": now, "auth_time": now, "exp": now + 3600, **claims}
    return sign(payload, "RS256")


def sign(payload, alg):
    if alg == "ES256":
        return jwt.encode(payload, EC_KEY, algorithm="ES256", headers={"kid": "ec-1"})
    if alg == "RS256":
        return jwt.encode(payload, RSA_KEY, algorithm="RS256", headers={"kid": "rsa-1"})
    if alg == "HS256":
        return jwt.encode(payload, "shared-secret-for-a-legacy-project-0123456789", algorithm="HS256",
                          headers={"kid": "rsa-1"})
    # Hand-built: an unsigned token is exactly what a forger would send.
    def part(value):
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()
    return f"{part({'alg': 'none', 'typ': 'JWT', 'kid': 'rsa-1'})}.{part(payload)}."


def browser():
    client = APIClient(raise_request_exception=False)
    client.credentials(HTTP_ORIGIN=ORIGIN)
    return client


def nonce(client, provider):
    response = client.post("/api/v1/auth/social/nonce", {"provider": provider, "surface": "member",
                           "delivery": "web", "client_platform": "web"}, format="json")
    assert response.status_code == 200, response.data
    return response.data["nonce"]


def exchange(client, slug, token, raw_nonce=None, **extra):
    raw_nonce = raw_nonce if raw_nonce is not None else nonce(client, f"oidc:{slug}")
    return client.post(f"/api/v1/auth/social/hosted/{slug}/exchange",
                       {"token": token, "nonce": raw_nonce, **extra}, format="json")
