"""The route tables of `docs/mobile/MOBILE-API-0.12.0.md`, worked out from the code.

Every operation of the OpenAPI snapshot is one row: whether a phone may call it, with which grant, and whether it asks for a
recent proof. Superadmin operations get no row: a superadmin never holds a phone token (decision 356).
"""
import functools
import json
import re
from typing import NamedTuple

from django.test import RequestFactory

from apps.accounts.delegated_routes import DELEGABLE, MEMBERSHIP_ONLY, PLATFORM_ONLY, SIGNED_PROTOCOL, route_class
from apps.accounts.permissions import IsSuperadmin
from apps.accounts.surface_policy import (
    _NATIVE_MEMBER_MAY_USE, _NATIVE_MEMBER_REFUSED, _PLATFORM_AGGREGATE_ROUTES,
)
from apps.accounts.authentication import _member_surface_path_allowed
from apps.admin_api.permissions import IsActiveSuperAdmin
from apps.backup.views_recovery import IsSuperadminOrRecoveryPrincipal
from apps.makerspaces.origin_scope_native_member import member_owned_route_targets
from apps.makerspaces.origin_scope_native_slug import native_slug_targets
from apps.makerspaces.origin_scope_native_staff import native_staff_targets
from apps.makerspaces.origin_scope_routes import QUERY_SCOPED_ROUTES, request_route_targets
from apps.makerspaces.origin_scope_routes_mobstaff import _SUPERADMIN, NATIVE_STAFF_WEB_ONLY
from apps.makerspaces.origin_scope_routes_public_pages import GLOBAL_ROUTES
from apps.notifications import browser_firebase_permissions
from tests.api_r2.native_session_checks import ALWAYS, FULL, SOMETIMES, STEP, view_checks
from tests.api_r2.spa_staff_routes import ROOT, match_for

SUPERADMIN_PERMISSIONS = {IsSuperadmin, IsActiveSuperAdmin, IsSuperadminOrRecoveryPrincipal}
METHODS = ("get", "post", "put", "patch", "delete")
SECTIONS = MEMBER, STAFF, OTHER = ("Member and public", "Staff and space manager", "Other")
OK, WEB_ONLY, OWN_CREDENTIAL = "ok", "web-only", "n/a"
ACCOUNT_SCHEMES = {"jwtAuth", "personalAccessToken", "oauth2"}

_ORGANIZATION = "organization authority stays in the browser"
_LINK_NATIVELY = "needs the web page's origin; app: `POST /auth/social/providers`"
_SIGN_IN_NATIVELY = "needs the web page's origin; app: `POST /auth/social/oidc/{slug}`"
#: Sign-in routes that a phone token is not refused on, but that only work, or only make sense, in a browser: they bind to the
#: page's origin or keep the refresh token in a cookie.
BROWSER_FLOW = {
    "auth-login": "refresh token in a cookie; app: `POST /auth/device/login`",
    "auth-refresh": "refresh token in a cookie; app: `POST /auth/device/refresh`",
    "auth-logout": "ends the cookie session; app: `POST /auth/device/logout`",
    "auth-claim-redeem": "refresh token in a cookie",
    "auth-account-merge-passkey-options": "needs the web page's origin; the other proofs work in the app",
    "auth-browser-state": "reads the browser's cookies",
    "auth-passkeys-authenticate-options": "app: `POST /auth/device/passkey/options`",
    "auth-passkeys-authenticate-verify": "app: `POST /auth/device/passkey/login`",
    "auth-security-alerts-sign-in": "the e-mailed link opens in the browser, refresh token in a cookie",
    "auth-reauth-enrollment-email": "needs the web page's origin",
    "auth-reauth-enrollment-confirm": "needs the web page's origin",
    "social-github-browser-start": "app: `POST /auth/social/github/device/authorize`",
    "social-github-browser-callback": "app: `POST /auth/social/github/device`",
    "social-github-link-start": _LINK_NATIVELY, "social-oidc-link-start": _LINK_NATIVELY,
    "social-link-callback": _LINK_NATIVELY, "social-hosted-link": "needs the web page's origin",
    "social-oidc-browser-start": _SIGN_IN_NATIVELY, "social-oidc-browser-callback": _SIGN_IN_NATIVELY,
    "social-hosted-exchange": "needs the web page's origin",
}
#: Called by a station, a display, a wallet, a provider or the server's own tooling, never with a person's token.
MACHINES = re.compile(
    r"/(health|metrics|internal|webhooks|managed-hosting/webhooks|payments/connect|event-checkin-stations|kiosk-stations"
    r"|space-displays|booking-integration|device|wallet/apple)(/|$)"
    r"|/integrations/.*(/webhook$|/inbound$|/oauth/callback$|/twilio/\{generation\}/status/)")

#: Public reads that refuse any phone token, so an app calls them without one.
WITHOUT_TOKEN = {"tenant-bootstrap": "public read: call it without a token, with `?slug=`"}


class Row(NamedTuple):
    section: str
    method: str
    path: str
    operation: str
    status: str
    note: str

    def line(self):
        return f"| {self.method} | `{self.path}` | `{self.operation}` | {self.status} | {self.note} |"


@functools.lru_cache(None)
def schema():
    return json.loads((ROOT / "frontend" / "openapi-schema.json").read_text(encoding="utf8"))


def short(path):
    return path.removeprefix("/api/v1")


def operations():
    """(METHOD, schema path, operation) of every operation of the snapshot."""
    for path, item in schema()["paths"].items():
        for method in METHODS:
            if method in item:
                yield method.upper(), path, item[method]


def _header_accepted(request, *, staff):
    """`origin_scope.native_scope` lets `X-Makerspace-Id` through on this route."""
    name, _targets, _invalid, recognized = member_owned_route_targets(request, request_route_targets)
    if name in GLOBAL_ROUTES:
        return False
    return recognized or native_slug_targets(request) is not None or (staff and native_staff_targets(request) is not None)


def _is_superadmin_only(name, view):
    permissions = set(getattr(view, "permission_classes", ()))
    return (route_class(name) == PLATFORM_ONLY or name in _PLATFORM_AGGREGATE_ROUTES
            or NATIVE_STAFF_WEB_ONLY.get(name) == _SUPERADMIN or bool(permissions & SUPERADMIN_PERMISSIONS))


def _own_credential(name, path, operation):
    """Signed by a machine, a station or a provider: no account token is read."""
    schemes = {scheme for choice in operation.get("security") or () for scheme in choice}
    signed = schemes and not schemes & ACCOUNT_SCHEMES and {} not in operation["security"]
    return bool(signed or route_class(name) == SIGNED_PROTOCOL or MACHINES.match(short(path)))


def _refuses_push(view):
    return any(permission.__module__ == browser_firebase_permissions.__name__
               for permission in getattr(view, "permission_classes", ()))


def _web_only_reason(name, view, checks, *, staff, accepted):
    if checks.get(FULL) == ALWAYS:
        return "403 `full_session_required`: browser only"
    if _refuses_push(view):
        return "browser push; app: `POST /integrations/push/devices`"
    if name in BROWSER_FLOW:
        return BROWSER_FLOW[name]
    if name in _NATIVE_MEMBER_REFUSED:
        return NATIVE_STAFF_WEB_ONLY.get(name) or _ORGANIZATION
    if name in NATIVE_STAFF_WEB_ONLY:
        reason = NATIVE_STAFF_WEB_ONLY[name]
        return _ORGANIZATION if reason.startswith("organization-derived") else reason
    if staff and not accepted:
        return _ORGANIZATION if "organization" in name else "no makerspace to select: 403"
    return None


def row_for(method, path, operation):
    """The row of one operation, or None for a superadmin operation."""
    concrete, match = match_for(path)
    assert match is not None, f"{path} is in the schema but not in the URL configuration"
    name, view = match.url_name, getattr(match.func, "view_class", None) or getattr(match.func, "cls", None)
    if _is_superadmin_only(name, view):
        return None
    made = functools.partial(Row, method=method, path=short(path), operation=operation["operationId"])
    if name in WITHOUT_TOKEN:
        return made(section=MEMBER, status=OWN_CREDENTIAL, note=WITHOUT_TOKEN[name])
    if _own_credential(name, path, operation):
        return made(section=OTHER, status=OWN_CREDENTIAL, note="called by a device, a station, a provider or the server itself")
    request = getattr(RequestFactory(), method.lower())(concrete)
    request.resolver_match = match
    staff = (route_class(name) in (DELEGABLE, MEMBERSHIP_ONLY) and not _member_surface_path_allowed(concrete)
             and name not in _NATIVE_MEMBER_MAY_USE)
    accepted = _header_accepted(request, staff=staff)
    handler = getattr(view, "actions", None) or getattr(match.func, "actions", None) or {}
    checks = view_checks(view, handler.get(method.lower(), method.lower()), method)
    section = STAFF if staff else MEMBER
    reason = _web_only_reason(name, view, checks, staff=staff, accepted=accepted)
    if reason:
        return made(section=section, status=WEB_ONLY, note=reason)
    marks = ["H?" if name in QUERY_SCOPED_ROUTES else "H"] if accepted else []
    if STEP in checks:
        marks.append("S" if checks[STEP] == ALWAYS else "S?")
    if checks.get(FULL) == SOMETIMES:
        marks.append("P")
    return made(section=section, status=OK, note=" ".join(marks) or "-")


def rows():
    found = [row for row in (row_for(*operation) for operation in operations()) if row]
    return sorted(found, key=lambda row: (SECTIONS.index(row.section), row.path, METHODS.index(row.method.lower())))


def superadmin_operations():
    return [operation for operation in operations() if row_for(*operation) is None]


ROW = re.compile(r"^\| (GET|POST|PUT|PATCH|DELETE) \| `([^`]+)` \| `([^`]+)` \| (ok|web-only|n/a) \| (.+) \|$", re.M)
