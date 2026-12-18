"""Live resolver inventory, including regex, unnamed, control and non-DRF routes.

Plain function views without a declared method contract remain conservative
candidates. They must receive a case/reason; treating them as GET would hide writes.
This module performs discovery once and never makes an HTTP request.
"""
from dataclasses import dataclass
from functools import lru_cache
import inspect

from django.urls import URLPattern, URLResolver, get_resolver

SAFE = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
STANDARD_WRITES = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class Route:
    template: str
    name: str
    method: str
    owner: str
    declared: bool

    @property
    def key(self):
        return self.name, self.method

    @property
    def identity(self):
        return self.template, self.name, self.method, self.owner


def methods(callback):
    actions = getattr(callback, "actions", None)
    if actions is not None:
        return set(actions), True
    cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if cls is not None:
        return {name for name in cls.http_method_names if hasattr(cls, name)}, True
    # Django require_http_methods/require_POST retains its closed method list
    # in the wrapper's closure. Follow every decorator, not just the last one.
    current, seen = callback, set()
    while inspect.isfunction(current) and id(current) not in seen:
        seen.add(id(current))
        closed = inspect.getclosurevars(current).nonlocals
        for name in ("request_method_list", "allowed_methods"):
            values = closed.get(name)
            if isinstance(values, (tuple, list, set, frozenset)):
                return {str(value).lower() for value in values}, True
        current = getattr(current, "__wrapped__", None)
    return {name.lower() for name in STANDARD_WRITES}, False


@lru_cache(maxsize=1)
def routes():
    found = []

    def walk(patterns, prefix="", namespace=""):
        for entry in patterns:
            template = prefix + str(entry.pattern)
            if isinstance(entry, URLResolver):
                child = namespace + (entry.namespace + ":" if entry.namespace else "")
                walk(entry.url_patterns, template, child)
            elif isinstance(entry, URLPattern):
                callback = entry.callback
                cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
                owner = cls or inspect.unwrap(callback)
                identity = owner.__module__ + "." + owner.__qualname__
                advertised, declared = methods(callback)
                for method in sorted({name.upper() for name in advertised} - SAFE):
                    found.append(Route(template, namespace + (entry.name or "<unnamed>"),
                                       method, identity, declared))

    walk(get_resolver().url_patterns)
    return tuple(found)
