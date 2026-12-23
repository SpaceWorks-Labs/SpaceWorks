"""B11 F1: providers gzip their keys, discovery and token answers; the size bound is on decoded bytes."""

import gzip
import io
import json

import pytest
from urllib3 import HTTPResponse

from apps.accounts import oidc_browser_http, oidc_pinned_http, social_jwt

PAYLOAD = {"keys": [{"kid": "one", "kty": "RSA"}]}


class Gzipped:
    """What ``requests`` hands back with ``stream=True``: ``raw`` still compressed."""

    status_code = 200

    def __init__(self, payload):
        body = gzip.compress(json.dumps(payload).encode())
        self.headers = {"Content-Encoding": "gzip", "Content-Length": str(len(body))}
        self.raw = HTTPResponse(body=io.BytesIO(body), headers=self.headers, preload_content=False,
                                decode_content=False)

    def close(self):
        self.raw.close()


def serve(monkeypatch, pinned, payload):
    answer = Gzipped(payload)
    if pinned:
        monkeypatch.setattr(oidc_pinned_http, "pinned_request", lambda method, url, **kwargs: answer)
    else:
        monkeypatch.setattr(social_jwt.requests, "get", lambda url, **kwargs: answer)


def keys(pinned):
    return social_jwt._fetch_jwks("google", "https://id.example/keys", refresh=True, pinned=pinned)


def discovery(pinned):
    return oidc_browser_http._json_request(
        "get", "https://id.example/discovery", unavailable=oidc_browser_http.OidcProviderUnavailable, pinned=pinned)


@pytest.mark.parametrize("pinned", [False, True])
def test_gzipped_bodies_are_decoded(monkeypatch, pinned):
    serve(monkeypatch, pinned, PAYLOAD)
    assert keys(pinned) == PAYLOAD["keys"]
    serve(monkeypatch, pinned, PAYLOAD)
    assert discovery(pinned) == PAYLOAD


@pytest.mark.parametrize("pinned", [False, True])
def test_small_compressed_body_cannot_expand_past_the_limit(monkeypatch, settings, pinned):
    settings.SOCIAL_AUTH_JWKS_MAX_BYTES = settings.OIDC_HTTP_MAX_BYTES = 1000
    bomb = {"keys": [], "padding": "a" * 100_000}
    assert len(gzip.compress(json.dumps(bomb).encode())) < 1000
    serve(monkeypatch, pinned, bomb)
    with pytest.raises(social_jwt.SocialProviderUnavailable):
        keys(pinned)
    serve(monkeypatch, pinned, bomb)
    with pytest.raises(oidc_browser_http.OidcProviderUnavailable):
        discovery(pinned)
