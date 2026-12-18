"""Resolver walk shared by the CX9 reconciliation route censuses (namespaced names, sample kwargs)."""
import uuid

from django.urls import URLResolver, get_resolver
from django.urls.converters import IntConverter, UUIDConverter

SPACE_KEYS = ("makerspace_id", "space_id")


def routes():
    """Yield ``(qualified_name, converters, view_class, route_text)`` for every named class-based route."""
    def walk(patterns, namespaces, prefix):
        for pattern in patterns:
            text = prefix + str(pattern.pattern)
            if isinstance(pattern, URLResolver):
                inner = namespaces + ([pattern.namespace] if pattern.namespace else [])
                yield from walk(pattern.url_patterns, inner, text)
                continue
            view = getattr(pattern.callback, "view_class", None)
            if pattern.name and view is not None:
                converters = dict(getattr(pattern.pattern, "converters", {}))
                regex = getattr(pattern.pattern, "regex", None)
                if not converters and regex is not None:
                    converters = {name: None for name in regex.groupindex}
                yield ":".join(namespaces + [pattern.name]), converters, view, text
    yield from walk(get_resolver().url_patterns, [], "")


def sample_kwargs(converters, space_id):
    """A value of the right shape per path argument; the tenant argument names the given space."""
    values = {}
    for key, converter in converters.items():
        if key in SPACE_KEYS:
            values[key] = space_id
        elif isinstance(converter, UUIDConverter):
            values[key] = uuid.UUID(int=1)
        elif isinstance(converter, IntConverter):
            values[key] = 1
        else:
            values[key] = "x"
    return values
