"""What identifies each registered surface (decision 1195, CITE-AUDIT): the part that needs Django.

``surface_facts()`` -> ``{key: Fact}`` for every HTTP write route, /control/ admin action and management command:
the URL names, the normalised path, the view class/function names and the service/workflow functions the handler
calls (resolved at runtime through the view module's globals, so each name is the one the code really binds).
``call_idents`` is the shared extractor; helpers local to the view module are followed, not counted.
"""
from __future__ import annotations

import ast
import inspect
import textwrap
from dataclasses import dataclass, field
from functools import lru_cache

from . import route_enum

_SKIP_MODULES = ("models", "serializers", "permissions", "validators", "schemas", "constants", "enums")
_LOCAL_MODULES = ("views", "admin", "api", "actions")
_DEPTH = 3
# Names that identify no route: HTTP verbs, DRF action names and framework base classes.
_GENERIC = {"", "get", "post", "put", "patch", "delete", "create", "update", "partial_update", "destroy", "list",
            "retrieve", "handler", "view", "APIView", "ViewSet", "ViewSetMixin", "GenericAPIView", "ModelViewSet",
            "GenericViewSet", "WrappedAPIView", "perform_create", "perform_update", "perform_destroy"}


@dataclass
class Fact:
    kind: str
    name: str | None = None
    full_name: str | None = None
    route: str | None = None
    module: str = ""
    views: set = field(default_factory=set)
    idents: set = field(default_factory=set)
    action: str | None = None
    command: str | None = None


def _origin(obj) -> str:
    return getattr(obj, "__module__", "") or ""


def _countable(obj, owner_module: str) -> bool:
    origin = _origin(obj)
    last = origin.rpartition(".")[2]
    if not origin.startswith("apps.") or origin == owner_module or last.startswith(_SKIP_MODULES):
        return False
    if last.startswith(_LOCAL_MODULES) or last.startswith("_"):
        return False
    if inspect.isclass(obj):
        from django.db.models import Model

        if issubclass(obj, (Model, BaseException)) or obj.__name__.endswith(("Serializer", "Permission")):
            return False
    return inspect.isfunction(obj) or inspect.isclass(obj)


def _followable(obj, owner_module: str) -> bool:
    origin = _origin(obj)
    last = origin.rpartition(".")[2]
    return origin.startswith("apps.") and inspect.isfunction(obj) and (origin == owner_module or last.startswith(_LOCAL_MODULES))


def _source_ast(fn):
    try:
        return ast.parse(textwrap.dedent(inspect.getsource(fn)))
    except (OSError, TypeError, SyntaxError, IndentationError):
        return None


def call_idents(fn, owner_module: str, cls=None, _seen=None, depth=0) -> set:
    """Names of the service-level callables ``fn`` calls, following same-module helpers up to a bounded depth."""
    seen = _seen if _seen is not None else set()
    tree = _source_ast(inspect.unwrap(fn)) if callable(fn) else None
    glob = getattr(inspect.unwrap(fn), "__globals__", {}) if tree else {}
    out: set = set()
    if tree is None or id(fn) in seen:
        return out
    seen.add(id(fn))
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Call, ast.Attribute, ast.Name)):
            continue
        target = _lookup(node.func if isinstance(node, ast.Call) else node, glob, cls)
        if target is None:
            continue
        if _countable(target, owner_module):
            out.add(target.__name__)
        elif depth < _DEPTH and (inspect.isfunction(target) or inspect.ismethod(target)) and _followable(target, owner_module):
            out |= call_idents(target, owner_module, cls, seen, depth + 1)
        elif depth < _DEPTH and cls is not None and inspect.isfunction(target) and getattr(target, "__qualname__", "").startswith(cls.__name__ + "."):
            out |= call_idents(target, owner_module, cls, seen, depth + 1)
    return out


def _lookup(node, glob, cls):
    if isinstance(node, ast.Name):
        return glob.get(node.id)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        base = node.value.id
        if base in ("self", "cls") and cls is not None:
            return getattr(cls, node.attr, None)
        holder = glob.get(base)
        if inspect.ismodule(holder):
            return getattr(holder, node.attr, None)
    return None


def _handlers(callback, method: str):
    cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if cls is None:
        return None, [callback]
    actions = getattr(callback, "actions", None)
    name = (actions or {}).get(method.lower(), method.lower())
    fns = []
    for candidate in (name, "perform_" + {"post": "create", "put": "update", "patch": "update", "delete": "destroy"}.get(method.lower(), "")):
        fn = getattr(cls, candidate, None)
        if fn is None:
            continue
        if _origin(fn).startswith("rest_framework"):
            fns += [c.cell_contents for c in (getattr(fn, "__closure__", None) or ())
                    if inspect.isfunction(c.cell_contents) and _origin(c.cell_contents).startswith("apps.")]
        else:
            fns.append(fn)
    return cls, fns


def _http_facts(out: dict) -> None:
    from django.urls import get_resolver

    callbacks = {}
    for route, name, callback in route_enum._walk(get_resolver().url_patterns):
        callbacks.setdefault((route_enum.normalise(route), name), callback)
    for (key, method), info in route_enum.http_routes().items():
        callback = callbacks.get((info["route"], info["name"]))
        fact = Fact("http", name=info["name"].rpartition(":")[2] if info["name"] else None, full_name=info["name"],
                    route=info["route"], module=info["module"])
        if callback is not None:
            cls, fns = _handlers(callback, method)
            view = cls or callback
            fact.views = {getattr(view, "__name__", "")}
            for fn in fns:
                fact.views.add(getattr(fn, "__name__", ""))
                fact.idents |= call_idents(fn, info["module"], cls)
        fact.views -= _GENERIC
        out[(key, method)] = fact


def _control_facts(out: dict) -> None:
    from django.contrib import admin

    for (kind, label), _info in route_enum.control_actions().items():
        app, model_name, action = label.split(".", 2)
        fact = Fact("control", name=action, action=action, full_name=f"{app}_{model_name}")
        model = next((m for m in admin.site._registry if m._meta.app_label == app and m._meta.model_name == model_name), None)
        if model is not None:
            model_admin = admin.site._registry[model]
            fact.views = {type(model_admin).__name__, model.__name__}
            fn = getattr(model_admin, action, None) or next(
                (a for a in model_admin.actions if callable(a) and getattr(a, "__name__", "") == action), None)
            if callable(fn):
                fact.module = _origin(fn)
                fact.idents = call_idents(fn, _origin(fn), type(model_admin))
        out[(kind, label)] = fact


def _command_facts(out: dict) -> None:
    from importlib import import_module

    from django.apps import apps

    for (kind, name), info in route_enum.commands().items():
        fact = Fact("command", name=name, command=name)
        cfg = apps.get_app_config(info["module"])
        try:
            mod = import_module(f"{cfg.name}.management.commands.{name}")
        except Exception:  # noqa: BLE001 - a broken command is reported by the matrix guard, not here
            out[(kind, name)] = fact
            continue
        fact.module = mod.__name__
        command_cls = getattr(mod, "Command", None)
        if command_cls is not None and hasattr(command_cls, "handle"):
            fact.idents = call_idents(command_cls.handle, mod.__name__, command_cls)
        out[(kind, name)] = fact


@lru_cache(maxsize=1)
def surface_facts() -> dict:
    out: dict = {}
    _http_facts(out)
    _control_facts(out)
    _command_facts(out)
    return out
