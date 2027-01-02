"""Enumerate every state-changing surface of the API (decision 1123).

Three families, one key shape, so ``matrix_<module>.py`` registries and the coverage guard agree:

* HTTP routes      -> ``(route_name, METHOD)``; the route name when it is globally unique, else
  ``"path:<normalised route>"`` (a name shared by two patterns would otherwise merge them).
* /control/ admin  -> ``("control-action", "<app>.<action>")`` -- a write-capable admin action.
* commands         -> ``("command", "<name>")`` -- an app management command.

Django's own admin CRUD pages are not enumerated route by route: the admin actions carry the
state changes and the registered model admins are covered by the admin census.
"""
from __future__ import annotations

import re
from functools import lru_cache

WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
_GROUP = re.compile(r"\(\?P<(\w+)>[^)]*\)")


def normalise(route: str) -> str:
    route = _GROUP.sub(r"<\1>", route)
    route = re.sub(r"<(?:\w+:)?(\w+)>", r"<\1>", route)
    return "/" + route.replace("^", "").replace("$", "").replace(r"\Z", "").lstrip("/")


def _methods(callback) -> set[str]:
    actions = getattr(callback, "actions", None)  # DRF viewset: {"post": "create", ...}
    if actions:
        return {m.upper() for m in actions}
    cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if cls is None:
        return {"*"}  # plain function view: methods unknowable statically
    names = getattr(cls, "http_method_names", [])
    return {m.upper() for m in names if m not in ("options", "head", "get", "trace") and hasattr(cls, m)}


def _walk(patterns, prefix="", namespace=""):
    from django.urls import URLPattern, URLResolver

    for p in patterns:
        if isinstance(p, URLResolver):
            ns = f"{namespace}{p.namespace}:" if p.namespace else namespace
            yield from _walk(p.url_patterns, prefix + str(p.pattern), ns)
        elif isinstance(p, URLPattern):
            yield prefix + str(p.pattern), (namespace + p.name) if p.name else None, p.callback


@lru_cache(maxsize=1)
def http_routes() -> dict:
    """{(key, METHOD): {"route": str, "name": str|None, "module": str}} for every write route."""
    from django.urls import get_resolver

    raw = []
    for route, name, callback in _walk(get_resolver().url_patterns):
        if "format" in route and "(?P<format>" in route:
            continue  # DRF format-suffix twin of a route we already list
        module = getattr(getattr(callback, "cls", None) or getattr(callback, "view_class", callback), "__module__", "") or ""
        if module.startswith(("django.contrib.admin", "drf_spectacular", "django.views")):
            continue
        norm = normalise(route)
        methods = _methods(callback) & set(WRITE_METHODS + ("*",))
        if methods:
            raw.append((norm, name, module, methods))
    name_count: dict = {}
    for norm, name, _m, _ms in raw:
        if name:
            short = name.rpartition(":")[2]
            name_count[short] = name_count.get(short, 0) + 1
    out: dict = {}
    for norm, name, module, methods in raw:
        short = name.rpartition(":")[2] if name else None
        key = short if short and name_count[short] == 1 else f"path:{norm}"
        for m in methods:
            out[(key, m)] = {"route": norm, "name": name, "module": module}
    return out


def module_of(module_path: str) -> str:
    """apps.inventory.views_x -> inventory; anything else -> core."""
    parts = module_path.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "apps" else "core"


@lru_cache(maxsize=1)
def control_actions() -> dict:
    """{("control-action", "<app>.<action>"): {"module": app}} for every admin action."""
    from django.contrib import admin

    out = {}
    for model, model_admin in admin.site._registry.items():
        app = model._meta.app_label
        for action in getattr(model_admin, "actions", None) or []:
            name = action if isinstance(action, str) else getattr(action, "__name__", str(action))
            out[("control-action", f"{app}.{model._meta.model_name}.{name}")] = {"module": app}
        get_actions = getattr(model_admin, "get_actions", None)
        if get_actions:
            pass  # dynamic per-request actions are listed in model_admin.actions for this codebase
    return out


@lru_cache(maxsize=1)
def commands() -> dict:
    """{("command", "<name>"): {"module": app}} for every app-owned management command."""
    import pkgutil
    from importlib import import_module

    from django.apps import apps

    out = {}
    for cfg in apps.get_app_configs():
        if not cfg.name.startswith("apps."):
            continue
        try:
            pkg = import_module(f"{cfg.name}.management.commands")
        except ImportError:
            continue
        for mod in pkgutil.iter_modules(pkg.__path__):
            if not mod.name.startswith("_"):
                out[("command", mod.name)] = {"module": cfg.label}
    return out
