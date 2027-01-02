import hashlib
import json
import logging

import jwt
import requests
import urllib3
from django.conf import settings
from django.core.cache import cache

from apps.accounts import oidc_pinned_http

logger = logging.getLogger(__name__)


class SocialTokenError(Exception):
    pass


class SocialProviderUnavailable(Exception):
    pass


# The ONLY signature algorithms any provider may use, and the JWK key type each needs. Asymmetric
# only: an HS* token is verified with a shared secret, and this deployment stores none -- so an
# HS256 header is always a forgery attempt or a legacy Supabase project, refused either way.
ASYMMETRIC_KEY_TYPES = {"RS256": ("RSA", None), "ES256": ("EC", "P-256")}
# Per provider kind (`models_oidc.OidcProviderKind`). Supabase signs with RS256 or ES256 once a
# project moves to asymmetric keys; Firebase and every generic OIDC provider use RS256.
KIND_ALGORITHMS = {"oidc": ("RS256",), "supabase": ("RS256", "ES256"), "firebase": ("RS256",)}


def decode_rs256_token(raw_token, *, provider, jwks_url, issuer, audience, algorithms=("RS256",), pinned=False):
    """Verify a provider JWT. ``algorithms`` is the caller's explicit allow-list: the header's
    ``alg`` is only ever checked AGAINST it, never trusted to choose one."""
    allowed = tuple(algorithms)
    if not allowed or any(name not in ASYMMETRIC_KEY_TYPES for name in allowed):
        raise SocialTokenError("Invalid social identity token.")
    try:
        header = jwt.get_unverified_header(raw_token)
    except jwt.PyJWTError as exc:
        raise SocialTokenError("Invalid social identity token.") from exc
    alg = header.get("alg")
    if alg not in allowed or not header.get("kid"):
        raise SocialTokenError("Invalid social identity token.")
    last_error = None
    for refresh in (False, True):
        extra = {"pinned": True} if pinned else {}  # only Clerk pins; other callers keep the old call shape
        key = _key_for_kid(provider, jwks_url, header["kid"], alg, refresh=refresh, **extra)
        if key is None:
            continue
        try:
            return jwt.decode(
                raw_token,
                key=key,
                algorithms=[alg],
                audience=audience,
                issuer=issuer,
                leeway=settings.SOCIAL_AUTH_CLOCK_SKEW_SECONDS,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.InvalidSignatureError as exc:
            last_error = exc
            continue
        except (jwt.PyJWTError, TypeError, ValueError, OverflowError) as exc:
            raise SocialTokenError("Invalid social identity token.") from exc
    raise SocialTokenError("Invalid social identity token.") from last_error


# A rotated key is picked up at once, then at most this often per key set.
JWKS_REFETCH_SECONDS = 30


def _key_for_kid(provider, url, kid, alg, *, refresh, pinned=False):
    kty, curve = ASYMMETRIC_KEY_TYPES[alg]
    jwks = _fetch_jwks(provider, url, refresh=refresh, **({"pinned": True} if pinned else {}))
    for item in jwks:
        # The key must be of the header algorithm's type (and curve), and a key that names its own
        # `alg` must name this one: an RSA key is never used for ES256 or the reverse.
        if item.get("kid") != kid or item.get("kty") != kty or item.get("alg", alg) != alg:
            continue
        if curve is not None and item.get("crv") != curve:
            continue
        loader = jwt.algorithms.RSAAlgorithm if kty == "RSA" else jwt.algorithms.ECAlgorithm
        try:
            return loader.from_jwk(json.dumps(item))
        except (ValueError, TypeError, jwt.PyJWTError) as exc:
            raise SocialTokenError("Invalid provider signing key.") from exc
    return None


def _may_refetch(cache_key):
    try:
        return bool(cache.add(f"{cache_key}:refetch", 1, JWKS_REFETCH_SECONDS))
    except Exception:
        logger.warning("social_jwks_cache_read_failed")
        return True


def _fetch_jwks(provider, url, *, refresh, pinned=False):
    # Keyed by the URL too: re-pointing a provider must not keep serving the old project's keys.
    cache_key = f"social-jwks:{provider}:{hashlib.sha256(url.encode()).hexdigest()[:16]}"
    response = None
    try:
        # An unknown `kid` asks for a refetch; without an interval any token could make the server call out.
        if not refresh or not _may_refetch(cache_key):
            try:
                cached = cache.get(cache_key)
            except Exception:
                logger.warning("social_jwks_cache_read_failed")
                cached = None
            if isinstance(cached, list) and all(isinstance(key, dict) for key in cached):
                return cached
        # `pinned` (Clerk): resolve once, validate public, connect to that address (decision 1054, V1).
        options = {"timeout": settings.SOCIAL_AUTH_JWKS_TIMEOUT_SECONDS, "stream": True, "allow_redirects": False}
        # Two direct call sites (not a chosen callable) so the D06 outbound census sees BOTH the plain and the pinned request.
        if pinned:
            response = oidc_pinned_http.pinned_request("get", url, **options)
        else:
            response = requests.get(url, **options)
        if response.status_code != 200:
            raise SocialProviderUnavailable("Identity provider is unavailable.")
        length = int(response.headers.get("Content-Length") or 0)
        if length > settings.SOCIAL_AUTH_JWKS_MAX_BYTES:
            raise SocialProviderUnavailable("Identity provider is unavailable.")
        # requests leaves the body compressed on `raw`; the bound below applies to the decoded bytes.
        response.raw.decode_content = True
        body = response.raw.read(settings.SOCIAL_AUTH_JWKS_MAX_BYTES + 1)
        if len(body) > settings.SOCIAL_AUTH_JWKS_MAX_BYTES:
            raise SocialProviderUnavailable("Identity provider is unavailable.")
        data = json.loads(body)
        # A JSON array or scalar body used to reach `.get` and escape as AttributeError
        # (a 500) instead of "provider unavailable" (a 503).
        if not isinstance(data, dict):
            raise ValueError
        keys = data.get("keys")
        if not isinstance(keys, list) or len(keys) > 16 or not all(isinstance(key, dict) for key in keys):
            raise ValueError
        try:
            cache.set(cache_key, keys, settings.SOCIAL_AUTH_JWKS_CACHE_SECONDS)
        except Exception:
            logger.warning("social_jwks_cache_write_failed")
    except (
        SocialProviderUnavailable,
        requests.RequestException,
        # `response.raw.read` is urllib3, below requests' exception wrapping: a read
        # timeout or truncated body mid-stream raises urllib3's own errors (or OSError).
        urllib3.exceptions.HTTPError,
        OSError,
        ValueError,
        TypeError,
    ):
        logger.warning("social_jwks_unavailable", extra={"provider": provider, "error_code": "social_unavailable"})
        raise SocialProviderUnavailable("Identity provider is unavailable.") from None
    finally:
        if response is not None and hasattr(response, "close"):
            try:
                response.close()
            except Exception:
                logger.warning("social_jwks_response_close_failed")
    return keys
