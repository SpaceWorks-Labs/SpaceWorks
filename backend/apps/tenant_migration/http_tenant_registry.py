"""Classify one API URL pattern without calling its view or querying the database."""

from dataclasses import dataclass
import re

from apps.makerspaces import origin_scope_routes as origin

from .gate_policy_http import HTTP_EXEMPTIONS
from .http_tenant_downloads import DOWNLOAD_ROUTES
from .http_tenant_global import NON_TENANT
from .http_tenant_objects import (
    BODY_OBJECT_TARGETS, BODY_TARGETS, BODY_TOKENS, BULK_ROUTES, HOLDER_TARGETS,
    OBJECT_TARGETS, PATH_TOKENS, PROGRAMME_SLUG_ROUTES, QUERY_TARGETS,
)
from .http_tenant_protocols import STATION_PIN_ROUTES
from .http_tenant_public_links import PUBLIC_LEDGER_LINKS


@dataclass(frozen=True)
class TenantRoute:
    resolver: str
    selector: tuple = ()
    reason: str = ""
    parity_pending: bool = False

    @property
    def tenant_scoped(self):
        return self.resolver != "global"


BODY_RESOLVERS = frozenset({"body", "body_slug", "body_object", "body_token", "origin_body"})
API_PREFIX = "api/"
CAPTURE = re.compile(r"<(?:(?:\w+):)?(\w+)>")
NOTICE_RESOLVERS = frozenset({"origin", "origin_body", "id", "slug", "protected"})
DEVICE_NOTICE_ROUTES = frozenset({"devices:device-heartbeat", "devices:device-label-command-result"})
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
# These reads consume a bearer or update tenant state. They take a write boundary
# without turning a read-only space's ordinary view/export rule into a ban.
MUTATING_READS = DOWNLOAD_ROUTES | {"notification-media", "public-card-verification", "pay-link"}
# Access to existing charges is decided by ledger ownership, including when a
# normal public or member area is paused. Those routes still resolve the tenant.
SUSPENDED_LEDGER_READS = frozenset({
    "member-payment-history", "member-payment-documents", "member-payment-document-url",
    "payment-document-download",
})
# Member pages that answer a stranger by one rule (`makerspaces.space_relation`) and look the space up through
# `servable_queryset`, so a paused space is already "not found" there. Refusing them before the handler would answer
# faster than for a space that does not exist, which tells a stranger the paused one is there.
SELF_CONCEALING_ROUTES = frozenset({
    "member-my-usage", "member-guest-passes", "member-guest-invitations", "member-sponsored-guests",
    "member-sponsored-invites", "member-guardian-consents", "member-own-guardian-consent",
    "member-volunteer-hours", "member-volunteer-credits", "member-join-prefill",
    # Stores nothing, yet a POST: refusing a missing space before it would answer faster than a hidden one.
    "member-event-order-quote",
    # Counts are zero for every space outside the caller's scope, missing, paused or unrelated.
    "procurement:to-buy-counts",
})


def conceals_suspended_read(declaration, name):
    if name in SUSPENDED_LEDGER_READS | SELF_CONCEALING_ROUTES:
        return False
    # A collection filter is optional. Its own visibility filter supplies the
    # empty collection for a missing selector, not a detail endpoint's 404.
    return declaration.resolver != "query" or name in {
        "admin-search", "member-issue-loan-items", "member-messaging", "member-messaging-consent",
    }


def supports_notice(declaration, name, method):
    if name in DOWNLOAD_ROUTES:
        return method in {"GET", "HEAD"}
    if name in STATION_PIN_ROUTES:
        return method == "POST"
    return method not in SAFE_METHODS and (
        declaration is None or declaration.resolver in NOTICE_RESOLVERS or name in DEVICE_NOTICE_ROUTES
    )


def is_tenant_write(declaration, method):
    """The classified writes that participate in early HTTP concealment."""
    return method not in SAFE_METHODS and declaration is not None and declaration.tenant_scoped


def api_route(route):
    return route.lstrip("^/").startswith(API_PREFIX)


def tenant_route(route, view_name, method):
    """Read exact domain declarations before falling back to conventional URL captures."""
    from apps.accounts.claim_routes_public_pages import MAKERSPACE_PAGE_EDITORS
    from apps.accounts.programme_route_catalog import BY_NAME as programme
    from apps.accounts.reimbursement_route_catalog import BY_NAME as reimbursement
    from apps.apiclients.scope_registry import SCOPE_REGISTRY, TARGET_GLOBAL
    from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
    from apps.makerspaces.origin_scope_account_routes import STATION_ACCOUNT_ROUTES
    from apps.makerspaces.origin_scope_routes_members import MACHINE_ID_ROUTES
    from apps.makerspaces.origin_scope_routes_public_pages import (
        EVENT_CODE_ROUTES, EVENT_ROUTES, GLOBAL_ROUTES, HANDLE_ROUTES, SLUG_ROUTES,
    )

    name = (view_name or "").rsplit(":", 1)[-1]
    captures = CAPTURE.findall(route)
    if view_name in HTTP_EXEMPTIONS and view_name not in MUTATING_READS:
        # Lifecycle controls and signed ingress have their own admission. They
        # must remain reachable to reopen a gate or protect provider receipts.
        return TenantRoute("global", reason=HTTP_EXEMPTIONS[view_name])
    if view_name != name and view_name in NON_TENANT:
        return TenantRoute("global", reason=NON_TENANT[view_name])
    if device := DEVICE_ROUTES.get((view_name, "GET" if method == "HEAD" else method)):
        if device.auth_mode == DEVICE_SIGNATURE:
            return TenantRoute("device_header")
    if name in BODY_TARGETS and method in {"POST", "PUT", "PATCH", "DELETE"}:
        resolver = "body_slug" if name in {"device-staff-grant", "auth-staff-invitation-accept"} else "body"
        return TenantRoute(resolver, BODY_TARGETS[name])
    if name in BULK_ROUTES:
        return TenantRoute("bulk")
    for declarations, resolver in (
        (OBJECT_TARGETS, "object"), (QUERY_TARGETS, "query"), (BODY_OBJECT_TARGETS, "body_object"),
        (BODY_TOKENS, "body_token"), (PATH_TOKENS, "path_token"),
    ):
        if name in declarations:
            return TenantRoute(resolver, declarations[name])
    if name in HOLDER_TARGETS:
        return TenantRoute("holder")
    if name in DOWNLOAD_ROUTES:
        return TenantRoute("download")
    if name in PUBLIC_LEDGER_LINKS:
        return TenantRoute("ledger_link")
    if name == "admin-module-purge":
        return TenantRoute("id", ("makerspace_id",))
    if name in PROGRAMME_SLUG_ROUTES:
        return TenantRoute("programme_slug")
    if name in {"space-display-state", "space-display-state-header"}:
        return TenantRoute("display")
    if name == "wallet-guest-pass-download":
        return TenantRoute("guest_pass")
    if name == "one-click-unsubscribe":
        if method in {"GET", "HEAD"}:
            return TenantRoute("global", reason="Signed confirmation redirect without a tenant read or write.")
        return TenantRoute("unsubscribe")
    if name == "auth-oauth-consent":
        return TenantRoute("oauth_client")
    if name == "tenant-bootstrap":
        return TenantRoute("bootstrap")
    if name == "public-makerspace-availability":
        return TenantRoute("global", reason="Dedicated platform availability probe (decision 185).")
    if name in origin.BODY_SCOPED_ROUTES | origin.QR_PAYLOAD_ROUTES:
        return TenantRoute("origin_body")
    if name in programme or name in reimbursement:
        if (programme.get(name) or reimbursement[name])[1] == "account":
            return TenantRoute("global", reason="Account or cross-space programme operation without a single host.")
        return TenantRoute("programme" if name in programme else "reimbursement")
    if name in GLOBAL_ROUTES:
        return TenantRoute("global", reason="Organization-owned public pages or editing.")
    if name in (MAKERSPACE_PAGE_EDITORS | STATION_ACCOUNT_ROUTES | MACHINE_ID_ROUTES | HANDLE_ROUTES
                | EVENT_ROUTES | EVENT_CODE_ROUTES | SLUG_ROUTES | origin.REPLAY_TOKEN_ROUTES
                | origin.SERVICE_TOKEN_ROUTES | origin.CARD_VERIFY_TOKEN_ROUTES | origin.TARGET_SET_LOOKUPS.keys()
                | {"admin-makerspace", "payment-document-download", "notification-media"}):
        return TenantRoute("origin")
    if name in origin.MODEL_LOOKUPS and {"pk", "product_pk"}.intersection(captures):
        return TenantRoute("origin")
    if name in origin.QUERY_MAKERSPACE_PARAMS:
        return TenantRoute("query", (origin.QUERY_MAKERSPACE_PARAMS[name],))
    key = origin.MAKERSPACE_KWARG_ROUTES.get(name)
    if key in captures:
        return TenantRoute("id", (key,))
    for key in ("makerspace_id", "makerspace_pk", "makerspace_slug"):
        if key in captures:
            return TenantRoute("slug" if key.endswith("_slug") else "id", (key,))
    entry = SCOPE_REGISTRY.get((view_name, method))
    if entry is not None:
        if entry.target_mode == TARGET_GLOBAL:
            return TenantRoute("global", reason="Global target in the protected API-client registry.")
        return TenantRoute("protected")
    if name in NON_TENANT:
        return TenantRoute("global", reason=NON_TENANT[name])
    if name in BODY_TARGETS and method in SAFE_METHODS:
        return TenantRoute("global", reason="Account or staff collection read. Only the write selects one tenant.")
    if name in HTTP_EXEMPTIONS:
        return TenantRoute("global", reason=HTTP_EXEMPTIONS[name])
    return None


def api_route_declarations(patterns):
    from apps.apiclients.scope_registry import _concrete_methods, _urlconf_patterns

    for route, name, callback in _urlconf_patterns(patterns):
        if api_route(route):
            known_view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            for method in sorted(_concrete_methods(callback) if known_view else {""}):
                yield route, name, method, tenant_route(route, name, method)
