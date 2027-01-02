"""Inventory the tenant write operations in the active Django URLconf."""

from dataclasses import dataclass

from django.urls import get_resolver

from apps.apiclients.scope_registry import _concrete_methods, _urlconf_patterns

from .http_tenant_registry import BODY_RESOLVERS, CAPTURE, api_route, tenant_route
from .http_tenant_write_authority import write_authority


WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
UNKNOWN_METHOD = "<unknown method>"
WRITE_RESOLVERS = BODY_RESOLVERS | {
    "origin", "id", "slug", "query", "object", "path_token", "holder", "device_header",
    "programme", "programme_slug", "reimbursement", "unsubscribe", "oauth_client", "ledger_link",
    # Self-locking bulk views: every row's visibility is admitted before any tenant lock or
    # workflow runs (decision 1700; test_fx_rev_be.py locked/foreign/missing parity).
    "bulk",
}


@dataclass(frozen=True)
class TenantWriteOperation:
    route: str
    name: str | None
    method: str

    @property
    def key(self):
        return self.name or self.route, self.method

    @property
    def authority(self):
        return write_authority(*self.key)

    @property
    def declaration(self):
        return tenant_route(self.route, self.name, self.method)

    @property
    def resolvable(self):
        declaration = self.declaration
        if self.method == UNKNOWN_METHOD or declaration is None:
            return False
        captures = CAPTURE.findall(self.route)
        if declaration.resolver in {"id", "slug", "object"}:
            return bool(declaration.selector) and declaration.selector[0] in captures
        if declaration.resolver in {"path_token", "unsubscribe", "ledger_link"}:
            return "token" in captures
        # The client registry's broad token/handle modes do not by themselves
        # supply a write ownership lookup. A route using one needs a selector
        # in the tenant registry, as public-event-feedback does.
        return declaration.resolver in WRITE_RESOLVERS


def tenant_write_operations(patterns=None):
    """Keep paths for diagnostics, including aliases and unnamed routes."""
    if patterns is None:
        patterns = get_resolver().url_patterns
    for route, name, callback in _urlconf_patterns(patterns):
        inspectable = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        methods = _concrete_methods(callback) if inspectable else WRITE_METHODS
        for method in sorted(methods & WRITE_METHODS):
            declaration = tenant_route(route, name, method)
            if declaration is None and not api_route(route):
                continue
            if declaration is not None and not declaration.tenant_scoped:
                continue
            # A function without method metadata must not silently count as a
            # read-only URL. Report it once so its methods can be made inspectable.
            yield TenantWriteOperation(route, name, method if inspectable else UNKNOWN_METHOD)
            if not inspectable:
                break


def tenant_write_pairs(patterns=None):
    for operation in tenant_write_operations(patterns):
        yield operation.key


def tenant_write_coverage(patterns=None):
    declared = default_concealed = 0
    unresolvable = []
    for operation in tenant_write_operations(patterns):
        if not operation.resolvable:
            unresolvable.append(operation)
        elif operation.authority is not None:
            declared += 1
        else:
            default_concealed += 1
    return declared, default_concealed, sorted(unresolvable, key=lambda op: (*op.key, op.route))
