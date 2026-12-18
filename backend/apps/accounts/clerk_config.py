"""Clerk as a sign-in provider (decision 1031): one input, the Clerk frontend API URL.

Clerk is never a replacement account store. The deployment's Clerk instance acts as an OpenID
Connect server through a Clerk OAuth application; SpaceWorks keeps its own `User`, roles, MFA and
audit. The superadmin supplies the frontend API URL (``https://clerk.example.com`` for a
production instance, ``https://<name>.clerk.accounts.dev`` for a development one), the OAuth
application's client ID and, for a confidential application, its client secret (encrypted).

The issuer is that origin, verbatim and without a trailing slash (Clerk issues none), and the
JWKS URL is its ``/.well-known/jwks.json``; `oidc_browser_http.discover` refuses a discovery
document that points anywhere else. ``client_id`` is operator input, never derived.
"""

from urllib.parse import urlsplit

from django.utils.translation import gettext

from apps.accounts.hosted_idp_config import _HOST, _public_hostname

JWKS_PATH = "/.well-known/jwks.json"


def clerk_origin(value):
    """The normalized HTTPS origin of the Clerk frontend API, or None.

    HTTPS only, a public DNS name, no credentials, path, query or fragment, default port.
    """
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
    if parts.path or not parts.hostname or not _HOST.match(parts.hostname):
        return None
    if port not in (None, 443) or not _public_hostname(parts.hostname):
        return None
    return f"https://{parts.hostname}"


def clerk_config_problem(row):
    if clerk_origin(row.hosted_project) is None:
        return gettext("Give the Clerk frontend API URL, for example https://clerk.example.com.")
    if not (row.client_id or "").strip():
        return gettext("Give the Clerk OAuth application's client ID.")
    return None


def derive_clerk_fields(row):
    """Overwrite issuer and JWKS URL from the frontend API URL; blank on invalid input (fails closed)."""
    base = clerk_origin(row.hosted_project)
    row.hosted_project = base or (row.hosted_project or "").strip()
    row.issuer = base or ""
    row.jwks_url = f"{base}{JWKS_PATH}" if base else ""
    row.client_id = (row.client_id or "").strip()
