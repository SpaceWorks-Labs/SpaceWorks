"""Fixtures for the Clerk sign-in tests. Clerk's HTTP is always mocked; the real service is never called."""

import json
from datetime import timedelta

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.utils import timezone

from apps.accounts.models_login_methods import PlatformLoginMethods
from apps.accounts.models_oidc import OidcProvider
from tests.accounts.oidc_browser_helpers import JsonResponse

FRONTEND_API = "https://clerk.example.com"
CLIENT_ID = "clerk-client-123"
SECRET = "clerk-secret-value"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwk(kid="clerk-key-1"):
    value = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
    value.update(kid=kid, alg="RS256", use="sig")
    return value


def switch_on(**overrides):
    row, _ = PlatformLoginMethods.objects.get_or_create(pk=1)
    row.clerk_enabled = overrides.pop("clerk_enabled", True)
    for name, value in overrides.items():
        setattr(row, name, value)
    row.save()
    return row


def clerk_row(secret=SECRET, **overrides):
    values = {"slug": "clerk", "display_name": "Clerk", "kind": "clerk",
              "hosted_project": FRONTEND_API, "client_id": CLIENT_ID}
    values.update(overrides)
    row = OidcProvider(**values)
    if secret:
        row.set_client_secret(secret)
    row.save()
    return row


def discovery(row, **overrides):
    values = {"issuer": row.issuer, "authorization_endpoint": f"{row.issuer}/oauth/authorize",
              "token_endpoint": f"{row.issuer}/oauth/token", "jwks_uri": row.jwks_url}
    values.update(overrides)
    return values


def id_token(row, bound_nonce, *, kid="clerk-key-1", **claims):
    now = timezone.now()
    payload = {"iss": row.issuer, "aud": row.client_id, "sub": "user_clerk_1", "iat": now,
               "exp": now + timedelta(minutes=5), "nonce": bound_nonce, "email": "clerk-member@example.test",
               "email_verified": True, "name": "Clerk Member"}
    payload.update(claims)
    payload = {key: value for key, value in payload.items() if value is not None}
    return jwt.encode(payload, KEY, algorithm="RS256", headers={"kid": kid})


class Idp:
    """Mocked Clerk: discovery, JWKS and token endpoint. Records every token POST."""

    def __init__(self, monkeypatch, row, *, document=None, keys=None):
        self.row = row
        self.document = document or discovery(row)
        self.keys = [jwk()] if keys is None else keys
        self.posts = []
        self.token = None
        monkeypatch.setattr("apps.accounts.hosted_idp_config.assert_public_jwks_host", lambda url: None)
        self.headers = []
        # Clerk's HTTP goes through the pinned helper (decision 1054, V1); the pinning itself has its own tests.
        monkeypatch.setattr("apps.accounts.oidc_pinned_http.pinned_request", self.request)

    def request(self, method, url, **kwargs):
        return getattr(self, method)(url, **kwargs)

    def get(self, url, **kwargs):
        assert kwargs["allow_redirects"] is False
        if url == self.row.jwks_url:
            return JsonResponse({"keys": self.keys})
        assert url == f"{self.row.issuer}/.well-known/openid-configuration"
        return JsonResponse(self.document)

    def post(self, url, *, data, **kwargs):
        assert kwargs["allow_redirects"] is False
        self.posts.append((url, dict(data)))
        self.headers.append(kwargs.get("headers") or {})
        return JsonResponse({"id_token": self.token})
