"""Verify a Supabase Auth or Firebase Auth token, and spend it exactly once.

Signature, issuer, audience, required claims and clock skew are `social_jwt.decode_rs256_token`'s
work, with the kind's explicit algorithm allow-list -- there is one JWT verification path, not two.
What the hosted kinds add is the replay binding that a token nonce gives the other providers:

1. the exchange still burns an origin-bound one-time browser nonce (`consume_social_nonce`, the
   caller's job, before this module runs);
2. the token must be FRESH: ``iat`` (and Firebase's ``auth_time``) within `FRESHNESS`;
3. the token is SINGLE-USE: `spend_token` records its SHA-256 under a unique constraint inside
   the caller's sign-in/link transaction, so a second exchange is refused.
"""

import hashlib
from datetime import datetime, timedelta, timezone as dt_timezone

import jwt
from django.conf import settings
from django.db import IntegrityError, transaction

from apps.accounts.hosted_idp_config import assert_public_jwks_host
from apps.accounts.models_hosted_idp import HostedIdpConsumedToken
from apps.accounts.models_oidc import OidcProviderKind
from apps.accounts.social_jwt import KIND_ALGORITHMS, SocialTokenError, decode_rs256_token

FRESHNESS = timedelta(minutes=5)


class HostedTokenReplayed(SocialTokenError):
    """The token was already exchanged once."""


def token_sha256(raw_token):
    """SHA-256 of the token's DECODED header and payload -- what the signature covers, never the signature.

    The signature is not part of the token's identity: an ES256 signature (r, s) has a second valid
    form (r, n-s), and base64url has spare bits in a segment's last character, so hashing signature
    bytes would let one login be spent twice under different spellings. Every variant of one signed
    header+payload maps to one ledger row. Only called after verification succeeded, so the first two
    segments are known to decode.
    """
    head, payload = (jwt.utils.base64url_decode(part.encode()) for part in raw_token.split(".")[:2])
    return hashlib.sha256(head + b"." + payload).hexdigest()


def _timestamp(value):
    # bool is an int subclass: `true` is not a time.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SocialTokenError("Invalid social identity token.")
    try:
        return datetime.fromtimestamp(value, tz=dt_timezone.utc)
    except (OverflowError, OSError, ValueError) as exc:
        raise SocialTokenError("Invalid social identity token.") from exc


def _amr_timestamps(claims):
    """Supabase ``amr`` entries' sign-in times. Absent is fine; present but unreadable is refused."""
    if "amr" not in claims:
        return []
    amr = claims["amr"]
    if not isinstance(amr, list) or not amr:
        raise SocialTokenError("Invalid social identity token.")
    return [entry.get("timestamp") if isinstance(entry, dict) else None for entry in amr]


def _assert_fresh(claims, kind, now):
    """``iat`` (and ``auth_time``, which Firebase always sets; Supabase's ``amr`` sign-in time when
    present) inside the window, never ahead of it. A refresh token mints fresh-``iat`` access
    tokens for weeks; the authentication time is what proves the person is here now."""
    skew = timedelta(seconds=settings.SOCIAL_AUTH_CLOCK_SKEW_SECONDS)
    stamps = [claims.get("iat")]
    if "auth_time" in claims or kind == OidcProviderKind.FIREBASE:
        stamps.append(claims.get("auth_time"))
    if kind == OidcProviderKind.SUPABASE:
        amr = _amr_timestamps(claims)
        if amr:
            # The most recent method counts (a password then a later MFA step).
            stamps.append(max(_timestamp(value).timestamp() for value in amr))
    for stamp in stamps:
        moment = _timestamp(stamp)
        if moment < now - FRESHNESS - skew or moment > now + skew:
            raise SocialTokenError("Invalid social identity token.")


def _email_verified(claims):
    """Strict: only a literal top-level ``true`` counts; missing is unverified (no auto-link).

    Firebase sets it from the account. Supabase deliberately ignores ``user_metadata``: a signed-in Supabase user can rewrite their own
    user metadata (`auth.updateUser({data})`), so ``user_metadata.email_verified`` is attacker-
    controlled and would turn auto-linking into account takeover. Only a top-level claim -- which
    only Supabase Auth or the project's own server-side access-token hook can write -- is trusted.
    """
    return claims.get("email_verified") is True


def verify_hosted_token(raw_token, *, provider_row, now):
    """Claims for a fresh, correctly signed hosted-kind token, or `SocialTokenError`."""
    if provider_row.kind not in (OidcProviderKind.SUPABASE, OidcProviderKind.FIREBASE):
        raise SocialTokenError("Invalid social identity token.")
    assert_public_jwks_host(provider_row.jwks_url)
    claims = decode_rs256_token(
        raw_token,
        provider=provider_row.provider_key,
        jwks_url=provider_row.jwks_url,
        issuer=provider_row.issuer,
        audience=provider_row.client_id,
        algorithms=KIND_ALGORITHMS[provider_row.kind],
    )
    _assert_fresh(claims, provider_row.kind, now)
    subject = str(claims.get("sub") or "")
    if not subject or len(subject) > 255:
        raise SocialTokenError("Invalid social identity token.")
    if provider_row.kind == OidcProviderKind.SUPABASE and (
        claims.get("role") != "authenticated" or claims.get("is_anonymous") is True
    ):
        # An anonymous Supabase session proves no person; a service-role key is not a sign-in.
        raise SocialTokenError("Invalid social identity token.")
    firebase = claims.get("firebase") if isinstance(claims.get("firebase"), dict) else {}
    if provider_row.kind == OidcProviderKind.FIREBASE and firebase.get("sign_in_provider") == "anonymous":
        raise SocialTokenError("Invalid social identity token.")  # Firebase anonymous auth: no person either
    metadata = claims.get("user_metadata") if isinstance(claims.get("user_metadata"), dict) else {}
    name = claims.get("name") or metadata.get("full_name") or metadata.get("name") or ""
    return {
        "auth_time": claims.get("auth_time") or claims.get("iat"),
        "sub": subject,
        "email": str(claims.get("email") or "").strip().lower(),
        "email_verified": _email_verified(claims),
        "name": str(name).strip()[:200],
        "allow_auto_link": provider_row.allow_auto_link,
        "exp": claims["exp"],
    }


def spend_token(raw_token, *, provider_row, claims):
    """Record the token as used, inside the caller's transaction. Raises on a replay.

    Must run inside `transaction.atomic()` together with the sign-in or link it authorizes: if that
    fails and rolls back, the record goes with it and the (still fresh) token may be retried once
    more with a NEW one-time browser nonce -- never twice into a session.
    """
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("spend_token must run inside the sign-in transaction")
    skew = timedelta(seconds=settings.SOCIAL_AUTH_CLOCK_SKEW_SECONDS)
    try:
        with transaction.atomic():
            HostedIdpConsumedToken.objects.create(
                provider=provider_row.provider_key,
                token_sha256=token_sha256(raw_token),
                expires_at=_timestamp(claims["exp"]) + skew,
            )
    except IntegrityError as exc:
        raise HostedTokenReplayed("Invalid social identity token.") from exc
