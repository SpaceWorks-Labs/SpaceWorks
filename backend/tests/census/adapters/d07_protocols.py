"""Decision 581: input disposition and actual non-DRF protocol contracts."""
import inspect
import re
from functools import lru_cache

from tests.census.inventory_census_D07 import operations

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
PROTOCOL_REASONS = {
    "docs-root": "Decision 581; config.urls.docs_root returns the same static HTML for every verb.",
    "method-rejected": "Decision 581; Django dispatch/require_http_methods rejects undeclared writes with exact Allow.",
    "control-host": "Decisions 189/191 and 581; ControlPlaneReachMiddleware conceals every control operation from public peers before admission.",
    "oauth-consent": "Decision 581; urls_tokens.authorize_redirect forwards the query to the console consent screen for every verb.",
    "oauth-throttle": "Decision 581; urls_tokens._protocol_view applies its typed address-budget refusal before the toolkit protocol handler.",
}


def allowed_methods(callback):
    cls = getattr(callback, "view_class", None)
    if cls is not None:
        return tuple(method.upper() for method in cls.http_method_names
                     if callable(getattr(cls, method, None)) or (method == "head" and callable(getattr(cls, "get", None))))
    current, seen = callback, set()
    while inspect.isfunction(current) and current not in seen:
        seen.add(current)
        closed = inspect.getclosurevars(current).nonlocals
        for name in ("request_method_list", "allowed_methods"):
            if isinstance(closed.get(name), (list, tuple)):
                return tuple(str(value).upper() for value in closed[name])
        current = getattr(current, "__wrapped__", None)
    return None


@lru_cache(maxsize=1)
def protocol_cases():
    from config.urls import docs_root
    from config.control_plane_access import is_control_path
    from apps.apiclients.urls_tokens import authorize_redirect

    unique = {}
    for op in operations(api_only=False):
        path, callback, method = op.path, op.callback, op.method
        if method not in WRITE_METHODS:
            continue
        if getattr(callback, "cls", None) is not None:
            continue
        allowed = allowed_methods(callback)
        unwrapped = inspect.unwrap(callback)
        if is_control_path(path):
            unique[op.key] = (op, "control-host", ())
        elif callback is docs_root:
            unique[op.key] = (op, "docs-root", ())
        elif callback is authorize_redirect:
            unique[op.key] = (op, "oauth-consent", ())
        elif (unwrapped.__module__, unwrapped.__qualname__) == (
                "apps.apiclients.urls_tokens", "_protocol_view.<locals>.throttled"):
            unique[op.key] = (op, "oauth-throttle", ())
        elif allowed is not None and method not in allowed:
            # Wrappers may refuse first. Unknown protocols remain in the guard.
            if path.startswith("/control/") or "<" in path or any(x in path for x in ("(?", "^", "$")):
                continue
            unique[op.key] = (op, "method-rejected", allowed)
    return tuple(unique[key] for key in sorted(unique))


def protocol_keys():
    return {op.key for op, _kind, _allowed in protocol_cases()}


def protocol_path(op):
    """Concrete addresses for pre-handler protocols, never object-scope credit."""
    from django.urls import resolve
    from tests.census.inventory_census_D07 import PARAM
    # Django admin's final catch-all is a regex, not a converter. It still gets
    # an actual matching address, with a drift assertion on the mounted callback.
    path = re.sub(r"\(\?P<url>\.\*\)", "d07-protocol", op.path)
    path = re.sub(r"\(\?P<app_label>([\w|]+)\)", lambda match: match[1].split("|")[0], path)
    path = PARAM.sub(lambda match: {"int": "987654321", "uuid": "00000000-0000-0000-0000-000000000001"}
                    .get(match[1], "d07-protocol"), path)
    path = path.replace("^", "").removesuffix("$")
    assert not any(part in path for part in ("(?", "<", "$")), (op.key, "Review regex protocol address")
    assert resolve(path).func is op.callback, (op.key, path, "Protocol address resolves to a different callback")
    return path


def assert_oauth_protocol(client, op, kind, path):
    """Exercise the real wrapper; zero budget is admission proof, not issuance."""
    from urllib.parse import urlencode
    from django.conf import settings
    from django.core.cache import cache
    from django.test import override_settings

    headers = {"REMOTE_ADDR": "203.0.113.25"}
    # Send a valid CSRF proof even when a caller enables Django's CSRF checks.
    token = "c" * 32
    client.cookies[settings.CSRF_COOKIE_NAME] = token
    headers["HTTP_X_CSRFTOKEN"] = token
    if kind == "oauth-consent":
        query = urlencode([("state", "D07"), ("scope", "account:read")])
        response = client.generic(op.method, path + "?" + query, **headers)
        assert response.status_code == 302
        assert response.content == b""
        base = (settings.PUBLIC_APP_BASE_URL or "http://localhost:5000").rstrip("/")
        assert response["Location"] == base + "/oauth/authorize?" + query
    else:
        assert kind == "oauth-throttle"
        cache.clear()
        try:
            with override_settings(PERSON_CREDENTIAL_RATE_PER_MINUTE=0):
                response = client.generic(op.method, path, **headers)
            assert response.status_code == 429
            assert response.json() == {"error": "slow_down"}
            assert response["Retry-After"] == "60"
        finally:
            cache.clear()
