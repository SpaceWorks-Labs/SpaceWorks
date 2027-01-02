from django.conf import settings
from django.urls import URLPattern, URLResolver, get_resolver

from apps.apiclients.scope_registry_routes import (
    PUBLIC_ALL,
    PUBLIC_READ,
    PUBLIC_WRITE,
    SCOPE_REGISTRY,
    TARGET_GLOBAL,
    TARGET_PUBLIC_HANDLE,
    TARGET_MODES,
    TARGET_TENANT_SLUG,
    TARGET_TENANT_TOKEN,
    TARGET_CLIENT_SUBJECT,
    ScopeRegistryEntry,
)
from .scope_registry_exclusions import OWNER_SESSION_EXCLUSIONS, STAFF_ACCOUNT_EXCLUSIONS
from .scope_registry_reads import read_scope_vocabulary
from .scope_registry_public_pages import is_global_target, resolve_handle_target
from .scope_registry_requests import _request_match, resolve_view_name
from .scope_registry_verdicts import PEER_CLIENT_TYPE, ScopeObservation, peer_may_reach, target_allows

# Split across siblings to stay under the size ceiling: `scope_registry_exclusions`
# (session-only view names), `scope_registry_requests` (URL match caching) and
# `scope_registry_verdicts` (ScopeObservation, target_allows). Target resolution, lookup,
# classify and drift validation stay HERE on purpose: callers override `lookup`,
# `resolve_target`, `resolve_handle_target` and `_urlconf_routes` on this module, and the
# functions that use them must see the override.

LEGACY_SCOPE = "legacy:v1"
# `public:<area>:read|write` -- derived from the built registry so a tombstoned domain's
# routes take their area scopes with them (scope_registry_areas).
AREA_SCOPES = frozenset(
    f"public:{entry.area}:{entry.access}" for entry in SCOPE_REGISTRY.values() if entry.area
)
SCOPE_VOCABULARY = frozenset(
    {
        LEGACY_SCOPE,
        PUBLIC_READ,
        PUBLIC_WRITE,
        PUBLIC_ALL,
    }
) | read_scope_vocabulary() | AREA_SCOPES
BROWSER_SCOPES = frozenset(
    {
        LEGACY_SCOPE,
        PUBLIC_READ,
        PUBLIC_WRITE,
        PUBLIC_ALL,
    }
) | AREA_SCOPES


def lookup(view_name, method):
    # This provider fetch is authorized solely by a single-use media grant. It is
    # outside protected prefixes; public scopes must never substitute for its token.
    if view_name == "notification-media":
        return None
    if view_name in STAFF_ACCOUNT_EXCLUSIONS or view_name in OWNER_SESSION_EXCLUSIONS:
        return None
    if not view_name or not method:
        return None
    return SCOPE_REGISTRY.get((view_name, method.upper()))


def resolve_target(request, entry):
    if entry.target_mode == TARGET_GLOBAL:
        return None, True
    try:
        match = _request_match(request)
        kwargs = getattr(match, "kwargs", {}) or {}
        if entry.target_mode == TARGET_PUBLIC_HANDLE:
            return resolve_handle_target(request, match)
        if entry.target_mode == TARGET_CLIENT_SUBJECT:
            from .read_contract import resolve_read_target
            return resolve_read_target(request, match)
        if entry.target_mode == TARGET_TENANT_SLUG:
            from apps.makerspaces.lookup import get_public_makerspace

            # get_public_makerspace raises Http404 for an unknown or unservable
            # identifier, which the outer except turns into resolved=False. The
            # explicit None check keeps that contract if it ever starts returning
            # None instead: an unresolved tenant must never read as resolved, or
            # the fail-open this registry exists to close comes straight back.
            target = get_public_makerspace(kwargs.get("makerspace_slug"))
            return (target, True) if target is not None else (None, False)
        if entry.target_mode != TARGET_TENANT_TOKEN:
            return None, False
        token = kwargs.get("public_token")
        view_name = getattr(match, "view_name", None)
        from apps.accounts.programme_route_catalog import BY_NAME
        if view_name in BY_NAME:
            from apps.makerspaces.origin_scope_programme import programme_route_targets
            from apps.makerspaces.models import Makerspace
            _, targets, invalid, _ = programme_route_targets(view_name, kwargs)
            if invalid or len(targets) != 1:
                return None, False
            target = Makerspace.objects.filter(pk=next(iter(targets))).first()
            return target, target is not None
        if view_name == "public-profile":
            from .scope_registry_public_pages import resolve_card_target
            return resolve_card_target(request, kwargs.get("handle"))
        if view_name in {"public-profile-activity", "public-profile-events", "public-profile-projects", "public-profile-github"}:
            # Decision 304: the profile is global, so the tenant a machine client is checked against is
            # the person's home space (newest active, servable membership); a client is always the
            # logged-out audience, so the open-web consent still applies.
            from django.contrib.auth.models import AnonymousUser
            from apps.makerspaces.account_profile_access import resolve_by_handle
            from apps.makerspaces.profile_images import home_space
            profile, _ = resolve_by_handle(kwargs.get("handle"), AnonymousUser(), request)
            space = home_space(profile.user)
            return space, space is not None
        if view_name in {"public-event-code", "public-event-short-code"}:
            from apps.events.views_public_codes import api_client_target
            return api_client_target(request, view_name, kwargs)
        if view_name == "hardware_requests:request-status":
            from apps.hardware_requests.models import HardwareRequest

            row = HardwareRequest.objects.select_related("makerspace").filter(
                public_token=token
            ).first()
        elif view_name in {"public-printer-service-status", "public-machine-service-status"}:
            from apps.machines.models import MachineServiceRequest

            row = MachineServiceRequest.objects.select_related("makerspace").filter(
                public_token=token
            ).first()
        else:
            return None, False
        return (row.makerspace, True) if row is not None else (None, False)
    except Exception:
        return None, False


def resolve_target_once(request, entry):
    if hasattr(request, "_api_client_scope_target"):
        return request._api_client_scope_target
    result = resolve_target(request, entry)
    request._api_client_scope_target = result
    return result


def scope_allows(entry, scopes):
    scopes = frozenset(scopes or ())
    if not entry.required_scopes.issubset(scopes):
        return False
    if LEGACY_SCOPE in scopes and entry.legacy_v1:
        return True
    return not scopes.isdisjoint(entry.scopes)


def classify(request, client):
    view_name = resolve_view_name(request)
    method = request.method.upper()
    entry = lookup(view_name, method)
    if entry is None:
        return ScopeObservation(view_name, method, False, "no_registry_entry", None, None)

    target, resolved = resolve_target_once(request, entry)
    target_id = getattr(target, "pk", None)
    target_resolution = "global" if entry.target_mode == TARGET_GLOBAL or is_global_target(target) else "resolved"
    if not resolved:
        return ScopeObservation(view_name, method, False, "unresolved", False, None)
    if not target_allows(entry, client, target, resolved):
        return ScopeObservation(
            view_name, method, False, target_resolution, True, target_id
        )
    verdict = scope_allows(entry, client.scopes)
    if getattr(client, "client_type", None) == PEER_CLIENT_TYPE and not peer_may_reach(entry, method):
        verdict = False
    return ScopeObservation(
        view_name, method, verdict, target_resolution, True, target_id
    )


def _concrete_methods(callback):
    view_class = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if view_class is None:
        return set()
    actions = getattr(callback, "actions", None) or {}
    allowed = getattr(view_class, "http_method_names", ())
    methods = {
        method.upper()
        for method in ("get", "post", "put", "patch", "delete")
        if method in allowed
        and callable(getattr(view_class, actions.get(method, method), None))
    }
    if "head" in allowed and (
        "GET" in methods or callable(getattr(view_class, actions.get("head", "head"), None))
    ):
        methods.add("HEAD")
    return methods


def _urlconf_patterns(patterns, route="", namespaces=()):
    for pattern in patterns:
        full_route = route + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            child_namespaces = namespaces + ((pattern.namespace,) if pattern.namespace else ())
            yield from _urlconf_patterns(pattern.url_patterns, full_route, child_namespaces)
            continue
        if not isinstance(pattern, URLPattern):
            continue
        view_name = ":".join((*namespaces, pattern.name)) if pattern.name else None
        yield full_route, view_name, pattern.callback


def _urlconf_routes(patterns, route="", namespaces=()):
    for full_route, view_name, callback in _urlconf_patterns(patterns, route, namespaces):
        yield full_route, view_name, _concrete_methods(callback)


def _protected_prefixes():
    from .read_prefixes import mandatory_hmac_prefixes
    return tuple(prefix.lstrip("/") for prefix in dict.fromkeys(
        [*settings.HMAC_PROTECTED_PATH_PREFIXES, *mandatory_hmac_prefixes()]))


def validate_registry():
    routes = list(_urlconf_routes(get_resolver().url_patterns))
    prefixes = _protected_prefixes()
    protected = [
        (route, view_name, methods)
        for route, view_name, methods in routes
        if route.startswith(prefixes)
    ]
    # Stale is measured against the concrete protected (view_name, method) keys, not
    # against view names anywhere in the URLconf. Comparing names alone would keep an
    # obsolete authorization key whenever a handler drops a method, or when a route
    # moves out from behind a protected prefix while keeping its name.
    protected_keys = {
        (view_name, method)
        for _route, view_name, methods in protected
        for method in methods
    }
    from .scope_registry_messaging import DENIED_KEYS
    # Explicit denies are valid outside HMAC prefixes, but must still name a live operation.
    live_keys = {(name, method) for _route, name, methods in routes for method in methods}
    stale = sorted(key for key in SCOPE_REGISTRY if key not in protected_keys
                   and not (key in DENIED_KEYS and key in live_keys))
    # A protected route whose methods cannot be derived contributes nothing to
    # `missing`, so it would pass the completeness guard while being unregistered.
    # Report it as its own drift class: today every protected route is a class-based
    # view, and a future function-based one must fail this test rather than slip
    # through it. `(view_name, "")` marks the method set as undetermined.
    missing = sorted([
        (view_name, method)
        for _route, view_name, methods in protected
        for method in (methods or {""})
        if (view_name, method) not in SCOPE_REGISTRY
    ], key=lambda item: (item[0] or "", item[1]))
    return stale, missing


def unregistered_protected_routes():
    prefixes = _protected_prefixes()
    missing = [
        (route, view_name, method)
        for route, view_name, methods in _urlconf_routes(get_resolver().url_patterns)
        if route.startswith(prefixes)
        for method in (methods or {""})
        if (view_name, method) not in SCOPE_REGISTRY
    ]
    return sorted(missing, key=lambda item: (item[0], item[1] or "", item[2]))


__all__ = [
    "AREA_SCOPES", "BROWSER_SCOPES", "LEGACY_SCOPE",
    "PUBLIC_ALL", "PUBLIC_READ", "PUBLIC_WRITE", "SCOPE_REGISTRY",
    "SCOPE_VOCABULARY", "TARGET_GLOBAL", "TARGET_PUBLIC_HANDLE", "TARGET_MODES", "TARGET_TENANT_SLUG",
    "TARGET_TENANT_TOKEN", "ScopeObservation", "ScopeRegistryEntry", "classify",
    "lookup", "resolve_target", "resolve_target_once", "resolve_view_name",
    "scope_allows", "target_allows", "unregistered_protected_routes",
    "validate_registry",
]
