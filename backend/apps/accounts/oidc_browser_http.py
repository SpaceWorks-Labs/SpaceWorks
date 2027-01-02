"""Bounded OIDC discovery and authorization-code exchange."""

import base64
import json
import logging
import time
from urllib.parse import quote_plus, urlsplit

import requests
from urllib3.exceptions import HTTPError as Urllib3HTTPError
from django.conf import settings
from django.core.cache import cache

from apps.accounts import oidc_pinned_http

logger = logging.getLogger(__name__)


class OidcProviderUnavailable(Exception):
    pass


class OidcTokenRejected(Exception):
    pass


def discover(provider):
    if getattr(provider, "kind", None) == "clerk":
        _assert_clerk_issuer_host(provider)
    cache_key = (
        f"oidc-discovery:{provider.pk}:{provider.updated_at.timestamp()}:"
        f"{provider.issuer}"
    )
    try:
        cached = cache.get(cache_key)
    except Exception:
        logger.warning("oidc_discovery_cache_read_failed")
        cached = None
    if isinstance(cached, dict):
        return cached
    suffix = ".well-known/openid-configuration"
    url = (
        f"{provider.issuer}{suffix}"
        if provider.issuer.endswith("/")
        else f"{provider.issuer}/{suffix}"
    )
    document = _json_request(
        "get", url, unavailable=OidcProviderUnavailable, pinned=getattr(provider, "kind", None) == "clerk"
    )
    if document.get("issuer") != provider.issuer:
        raise OidcProviderUnavailable()
    for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        if not _is_https_endpoint(document.get(name)):
            raise OidcProviderUnavailable()
    if getattr(provider, "kind", None) == "clerk":
        _assert_clerk_document(provider, document)
    try:
        cache.set(
            cache_key, document,
            max(1, min(int(settings.OIDC_DISCOVERY_CACHE_SECONDS), 3600)),
        )
    except Exception:
        logger.warning("oidc_discovery_cache_write_failed")
    return document


def exchange_code(provider, document, *, code, redirect_uri, code_verifier):
    data = {
        "grant_type": "authorization_code",
        "client_id": provider.client_id,
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    headers = None
    clerk = getattr(provider, "kind", None) == "clerk"
    if clerk:
        # The secret goes only to a token endpoint `discover` proved is on the issuer's own host and
        # port, and the POST itself re-validates and pins the address (decision 1054, V1).
        method = _clerk_auth_method(document, provider.client_secret_set)
        if method == "client_secret_post":
            data["client_secret"] = _clerk_secret(provider)
        elif method == "client_secret_basic":
            pair = f"{quote_plus(provider.client_id)}:{quote_plus(_clerk_secret(provider))}"
            headers = {"Authorization": "Basic " + base64.b64encode(pair.encode()).decode()}
    payload = _json_request(
        "post",
        document["token_endpoint"],
        unavailable=OidcProviderUnavailable,
        rejected=OidcTokenRejected,
        data=data,
        headers=headers,
        pinned=clerk,
    )
    if payload.get("error") or not isinstance(payload.get("id_token"), str):
        raise OidcTokenRejected()
    token = payload["id_token"].strip()
    if not token or len(token) > 16384:
        raise OidcTokenRejected()
    return token


def _json_request(method, url, *, unavailable, rejected=None, data=None, headers=None, pinned=False):
    started = time.monotonic()
    response = None
    try:
        options = {
            "data": data,
            **({"headers": headers} if headers else {}),
            "timeout": settings.OIDC_HTTP_TIMEOUT_SECONDS,
            "stream": True,
            "allow_redirects": False,
        }
        # Two direct call sites (not a chosen callable) so the D06 outbound census sees BOTH the plain and the pinned request.
        if pinned:
            response = oidc_pinned_http.pinned_request(method, url, **options)
        else:
            response = getattr(requests, method)(url, **options)
        if time.monotonic() - started > settings.OIDC_HTTP_TIMEOUT_SECONDS:
            raise unavailable()
        length = int(response.headers.get("Content-Length") or 0)
        if length > settings.OIDC_HTTP_MAX_BYTES:
            raise unavailable()
        # requests leaves the body compressed on `raw`; the bound below applies to the decoded bytes.
        response.raw.decode_content = True
        body = response.raw.read(settings.OIDC_HTTP_MAX_BYTES + 1)
        if time.monotonic() - started > settings.OIDC_HTTP_TIMEOUT_SECONDS:
            raise unavailable()
        if len(body) > settings.OIDC_HTTP_MAX_BYTES:
            raise unavailable()
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError
        if response.status_code != 200:
            if (
                rejected is not None
                and 400 <= response.status_code < 500
                and payload.get("error")
            ):
                raise rejected()
            raise unavailable()
        return payload
    except unavailable:
        raise
    except (requests.RequestException, Urllib3HTTPError, OSError, ValueError, TypeError) as exc:
        raise unavailable() from exc
    finally:
        if response is not None:
            close = getattr(response, "close", None)
            if close is not None:
                try:
                    close()
                except Exception:
                    logger.warning("oidc_response_close_failed")


def _is_https_endpoint(value):
    if not isinstance(value, str):
        return False
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return False
    return bool(
        parsed.scheme == "https"
        and parsed.hostname
        and port != 0
        and parsed.username is None
        and parsed.password is None
        and not parsed.fragment
    )


def _assert_clerk_issuer_host(provider):
    """Clerk instances are public: refuse an issuer that resolves to a private address (SSRF)."""
    from apps.accounts.hosted_idp_config import assert_public_jwks_host
    from apps.accounts.social_jwt import SocialProviderUnavailable

    try:
        assert_public_jwks_host(provider.issuer)
    except SocialProviderUnavailable:
        raise OidcProviderUnavailable() from None


def _assert_clerk_document(provider, document):
    """Discovery may not move the keys or the secret-bearing token endpoint off the Clerk host."""
    netloc = urlsplit(provider.issuer).netloc
    if document.get("jwks_uri") != provider.jwks_url:
        raise OidcProviderUnavailable()
    for name in ("authorization_endpoint", "token_endpoint"):
        parts = urlsplit(document[name])
        try:
            port = parts.port
        except ValueError:
            raise OidcProviderUnavailable() from None
        # Full netloc, not just the hostname: another port of the same host is another service.
        if parts.netloc != netloc or port not in (None, 443):
            raise OidcProviderUnavailable()


def _clerk_auth_method(document, has_secret):
    """The token-endpoint client authentication, read from discovery (decision 1054, O3).

    A secret goes by ``client_secret_basic`` (preferred) or ``client_secret_post``; with neither
    offered it is withheld and ``none`` (PKCE only) is used if listed, else the login is refused. A
    blank secret uses ``none``, unless the endpoint offers only secret-based methods, which refuses.
    Discovery that omits the list means the OIDC default, ``client_secret_basic``.
    """
    listed = document.get("token_endpoint_auth_methods_supported")
    if "token_endpoint_auth_methods_supported" not in document:
        return "client_secret_basic" if has_secret else "none"
    if not isinstance(listed, list) or not all(isinstance(method, str) for method in listed):
        raise OidcProviderUnavailable()
    if has_secret:
        for method in ("client_secret_basic", "client_secret_post"):
            if method in listed:
                return method
    elif "none" in listed or not {"client_secret_basic", "client_secret_post"} & set(listed):
        return "none"
    if has_secret and "none" in listed:
        return "none"
    raise OidcProviderUnavailable()


def _clerk_secret(provider):
    from cryptography.fernet import InvalidToken
    from django.core.exceptions import ImproperlyConfigured

    try:
        return provider.get_client_secret()
    except (InvalidToken, ImproperlyConfigured, ValueError, UnicodeError):
        logger.warning("clerk_credentials_unavailable")
        raise OidcProviderUnavailable() from None
