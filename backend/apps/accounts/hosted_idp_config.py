"""Supabase Auth and Firebase Auth as provider KINDS of `OidcProvider` (ledger decision 949).

They are sign-in providers like Google, never a replacement account store: SpaceWorks keeps its
own `User`, roles, MFA and audit, and the hosted service only proves who the person is. Each kind
fixes issuer, JWKS URL, audience and algorithms from one public input, so an operator cannot
mistype them, and nothing secret is ever stored (verification needs only the public JWKS):

* Supabase: input is the project URL (``https://<ref>.supabase.co``) or its custom auth domain.
  Issuer ``<url>/auth/v1``, JWKS ``<issuer>/.well-known/jwks.json``, ``aud=authenticated``,
  RS256 or ES256. A legacy HS256 (shared-secret) project cannot be verified without its secret,
  so it is refused until it rotates to asymmetric signing keys.
* Firebase: input is the project ID. Issuer ``https://securetoken.google.com/<id>``,
  ``aud=<id>``, Google's securetoken JWKS, RS256.
"""

import ipaddress
import re
import socket
from urllib.parse import urlsplit

from django.utils.translation import gettext
from apps.outbound_policy import refusal

SUPABASE_AUDIENCE = "authenticated"
FIREBASE_JWKS_URL = "https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com"
FIREBASE_ISSUER_PREFIX = "https://securetoken.google.com/"
# Firebase/Google Cloud project IDs: 6-30 lowercase letters, digits and hyphens.
_FIREBASE_PROJECT = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_FIREBASE_API_KEY = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
_HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_UPSTREAM = re.compile(r"^[a-z][a-z0-9_.-]{1,39}$")
MAX_UPSTREAM = 8
# The upstream choices a browser button may offer, per kind. Supabase passes the name to
# `/auth/v1/authorize?provider=`; Firebase maps it to its SDK provider class (`hostedIdp.ts`).
SUPABASE_UPSTREAMS = frozenset((
    "apple", "azure", "bitbucket", "discord", "facebook", "figma", "github", "gitlab", "google",
    "kakao", "keycloak", "linkedin_oidc", "notion", "slack_oidc", "spotify", "twitch", "twitter",
    "workos", "zoom",
))
FIREBASE_UPSTREAMS = frozenset(("google", "github", "microsoft", "apple", "yahoo", "twitter", "facebook"))


# Suffixes that only ever name internal hosts. A Supabase custom auth domain is public DNS.
_INTERNAL_SUFFIXES = (".local", ".localhost", ".internal", ".lan", ".home", ".corp", ".intranet", ".test",
                      ".example", ".invalid", ".localdomain")


def _public_hostname(host):
    if host.endswith(_INTERNAL_SUFFIXES):
        return False
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return True
    return False  # an IP literal is never a Supabase project or custom auth domain


def assert_public_jwks_host(url):
    """Refuse a JWKS fetch whose host resolves to a private, loopback or link-local address.

    Checked at fetch time (DNS can change after the row was saved). Fails closed: a name that does
    not resolve is "provider unavailable". Hosted kinds only; generic OIDC may legitimately be internal.
    """
    from apps.accounts.social_jwt import SocialProviderUnavailable

    try:
        parts = urlsplit(url or "")
        if parts.scheme != "https" or not parts.hostname or parts.port not in (None, 443):
            raise ValueError
        for info in socket.getaddrinfo(parts.hostname, 443, proto=socket.IPPROTO_TCP):
            if refusal(info[4][0]):
                raise ValueError
    except (ValueError, OSError):
        raise SocialProviderUnavailable("Identity provider is unavailable.") from None


def _supabase_base(value):
    """The normalized project origin, or None. HTTPS host only: no path, query or credentials."""
    raw = (value or "").strip().rstrip("/")
    if any(ord(char) < 32 or ord(char) == 127 for char in raw):
        return None
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme != "https" or parts.username or parts.password or parts.query or parts.fragment:
        return None
    if parts.path not in ("", "/auth/v1") or not parts.hostname or not _HOST.match(parts.hostname):
        return None
    if port not in (None, 443) or not _public_hostname(parts.hostname):
        return None
    return f"https://{parts.hostname}"


def hosted_config_problem(row):
    """Why a hosted row cannot be verified or offered, or None. Generic OIDC rows pass."""
    from apps.accounts.models_oidc import OidcProviderKind

    upstream = row.upstream_providers
    if row.kind == OidcProviderKind.OIDC:
        return None
    if row.kind == OidcProviderKind.CLERK:
        from apps.accounts.clerk_config import clerk_config_problem

        return clerk_config_problem(row)
    allowed = SUPABASE_UPSTREAMS if row.kind == OidcProviderKind.SUPABASE else FIREBASE_UPSTREAMS
    if (not isinstance(upstream, list) or not upstream or len(upstream) > MAX_UPSTREAM
            or not all(isinstance(name, str) and _UPSTREAM.match(name) and name in allowed for name in upstream)
            or len(set(upstream)) != len(upstream)):
        return gettext("List one to eight supported upstream sign-in providers, for example [\"google\"].")
    if row.kind == OidcProviderKind.SUPABASE:
        if _supabase_base(row.hosted_project) is None:
            return gettext("Give the Supabase project URL, for example https://abcd.supabase.co.")
        return None
    if row.kind == OidcProviderKind.FIREBASE:
        if not _FIREBASE_PROJECT.match((row.hosted_project or "").strip()):
            return gettext("Give the Firebase project ID (6-30 lowercase letters, digits and hyphens).")
        if not _FIREBASE_API_KEY.match((row.firebase_api_key or "").strip()):
            return gettext("Give the Firebase web API key from the project settings.")
        if not _HOST.match((row.firebase_auth_domain or "").strip().lower()):
            return gettext("Give the Firebase auth domain, for example my-project.firebaseapp.com.")
        return None
    return gettext("Unknown provider kind.")


def derive_hosted_fields(row):
    """Overwrite issuer, JWKS URL and audience of a hosted row from its one input.

    Invalid input leaves them blank, which `is_configured` reads as "not offered" -- a half-filled
    hosted row fails closed exactly like a half-filled generic OIDC row.
    """
    from apps.accounts.models_oidc import OidcProviderKind

    if row.kind == OidcProviderKind.OIDC:
        return
    if row.kind == OidcProviderKind.CLERK:
        from apps.accounts.clerk_config import derive_clerk_fields

        derive_clerk_fields(row)
        return
    row.hosted_project = (row.hosted_project or "").strip()
    row.firebase_api_key = (row.firebase_api_key or "").strip()
    row.firebase_auth_domain = (row.firebase_auth_domain or "").strip().lower()
    if row.kind == OidcProviderKind.SUPABASE:
        base = _supabase_base(row.hosted_project)
        row.hosted_project = base or row.hosted_project
        row.issuer = f"{base}/auth/v1" if base else ""
        row.jwks_url = f"{base}/auth/v1/.well-known/jwks.json" if base else ""
        row.client_id = SUPABASE_AUDIENCE if base else ""
        return
    project = row.hosted_project if _FIREBASE_PROJECT.match(row.hosted_project) else ""
    row.issuer = f"{FIREBASE_ISSUER_PREFIX}{project}" if project else ""
    row.jwks_url = FIREBASE_JWKS_URL if project else ""
    row.client_id = project


def public_hosted_fields(row):
    """What the browser needs to start a hosted sign-in. Public identifiers only."""
    from apps.accounts.models_oidc import OidcProviderKind

    fields = {"kind": row.kind, "upstream_providers": list(row.upstream_providers)}
    if row.kind == OidcProviderKind.SUPABASE:
        fields["project_url"] = row.hosted_project
    else:
        fields.update({"project_id": row.hosted_project, "api_key": row.firebase_api_key,
                       "auth_domain": row.firebase_auth_domain})
    return fields
