"""The source-gate boundary checked on every routed view, as the URL configuration serves it.

The AST scan reads classes written out in source. It cannot see a view built by a factory, a handler or an
authenticator a class inherits, or a plain Django view. This reads the routed objects themselves, so no file
or class name decides what is checked.
"""

import ast
import inspect
import textwrap

from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.views import APIView

from .gate_policy import HTTP_ANONYMOUS_EXEMPTIONS, HTTP_ANONYMOUS_PARTICIPANTS
from .gate_policy_routed import (
    HTTP_PLAIN_VIEWS, OPTIONAL_PLAIN_VIEWS, ROUTED_ANONYMOUS_EXEMPTIONS, ROUTED_ANONYMOUS_PARTICIPANTS,
)
from .source_gate_ast import calls_gate
from .source_gate_http_guards import DEVICE_AUTHENTICATOR, MUTATING_METHODS

# Each of these asserts the source gate once it knows who is calling.
GATED_AUTHENTICATORS = frozenset({
    "SpaceWorksJWTAuthentication", "PersonalAccessTokenAuthentication", "OAuthPersonAuthentication",
})
# These sign nobody in (the station cookie is read by the handler), so their views count as anonymous.
MARKER_AUTHENTICATORS = frozenset({"EventStationCookieAuthentication", "KioskStationCookieAuthentication"})
TENANT_ARGUMENTS = frozenset({"makerspace_id", "makerspace_slug", "public_code"})


def routed_views(patterns=None, prefix=""):
    """(view class or function, mutating methods a router maps to actions) for every routed view, ours or not."""
    for pattern in get_resolver().url_patterns if patterns is None else patterns:
        if isinstance(pattern, URLResolver):
            yield from routed_views(pattern.url_patterns, prefix + str(pattern.pattern))
        elif isinstance(pattern, URLPattern):
            callback = pattern.callback
            view = getattr(callback, "cls", None) or getattr(callback, "view_class", None) or callback
            view = inspect.unwrap(view)
            # Under /control/, Django's views and our admin methods (dotted plain names) belong to the admin
            # source gate and the /control/ page guard. Anywhere else every view is read or must be declared.
            admins = (prefix + str(pattern.pattern)).startswith("control/") and (
                not view.__module__.startswith("apps.") or not inspect.isclass(view) and "." in view.__qualname__)
            if not admins:
                yield view, getattr(callback, "actions", None) or {}


def _handlers(view, actions):
    names = {method: actions.get(method, method) for method in MUTATING_METHODS if not actions or method in actions}
    return {method: getattr(view, name) for method, name in names.items() if hasattr(view, name)}


def _participates(handler):
    handler = inspect.unwrap(handler)
    if TENANT_ARGUMENTS & set(inspect.signature(handler).parameters):
        return True
    return calls_gate(ast.parse(textwrap.dedent(inspect.getsource(handler))))


def _target(view, method=""):
    return ".".join(part for part in (view.__module__, view.__qualname__, method) if part)


def _handler_targets(view, method, handler):
    return {_target(view, method), f"{handler.__module__}.{handler.__qualname__}"}


def check_view(view, actions, error_class):
    declared_anywhere = set(HTTP_ANONYMOUS_EXEMPTIONS) | set(HTTP_ANONYMOUS_PARTICIPANTS)
    declared_anywhere |= set(ROUTED_ANONYMOUS_EXEMPTIONS) | set(ROUTED_ANONYMOUS_PARTICIPANTS)
    if not (inspect.isclass(view) and issubclass(view, APIView)):
        # A plain Django view signs in by session, which asserts no gate.
        if _target(view) not in HTTP_PLAIN_VIEWS and _target(view) not in OPTIONAL_PLAIN_VIEWS:
            raise error_class(f"plain Django view without a source-gate declaration: {_target(view)}")
        return
    handlers = _handlers(view, actions)
    if not handlers:
        return
    authenticators = [item.__name__ for item in view.authentication_classes]
    marked = bool(authenticators) and set(authenticators) <= MARKER_AUTHENTICATORS
    if marked or not authenticators or any(item.__name__ == "AllowAny" for item in _permissions(view)):
        for method, handler in handlers.items():
            if not _handler_targets(view, method, handler) & declared_anywhere and not _participates(handler):
                raise error_class(f"anonymous HTTP mutation bypasses the source gate: {_target(view, method)}")
    if marked or set(authenticators) <= GATED_AUTHENTICATORS or authenticators == [DEVICE_AUTHENTICATOR]:
        return
    raise error_class(f"mutating view overrides the gate authenticator: {_target(view)} -> {sorted(authenticators)}")


def _permissions(view):
    # `A | B` and `A & B` compose into holder objects without a name; AllowAny inside one admits no one extra.
    return [item for item in view.permission_classes if hasattr(item, "__name__")]


def validate_routed_views(error_class):
    found = list(routed_views())
    for view, actions in found:
        check_view(view, actions, error_class)
    plain = {_target(view) for view, _actions in found
             if not (inspect.isclass(view) and issubclass(view, APIView))}
    if stale := set(HTTP_PLAIN_VIEWS) - plain:
        raise error_class(f"stale plain view declarations: {sorted(stale)}")
    routed = set()
    for view, actions in found:
        if inspect.isclass(view) and issubclass(view, APIView):
            for method, handler in _handlers(view, actions).items():
                routed |= _handler_targets(view, method, handler)
    if stale := (set(ROUTED_ANONYMOUS_EXEMPTIONS) | set(ROUTED_ANONYMOUS_PARTICIPANTS)) - routed:
        raise error_class(f"stale routed declarations: {sorted(stale)}")
    return found
