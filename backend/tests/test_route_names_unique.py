"""One route name means one path: ``reverse()`` picks by name, so a shared name can send a link to the wrong view."""
from collections import defaultdict

from django.urls import URLResolver, get_resolver

# Exceptions, each by name with the reason it is safe.
ALLOWED: dict[str, str] = {}


def _routes(patterns, prefix="", namespace=""):
    for pattern in patterns:
        route = prefix + str(pattern.pattern)
        if isinstance(pattern, URLResolver):
            inner = f"{namespace}{pattern.namespace}:" if pattern.namespace else namespace
            yield from _routes(pattern.url_patterns, route, inner)
        elif pattern.name:
            yield namespace + pattern.name, route


def test_no_two_paths_share_a_route_name():
    paths = defaultdict(set)
    for name, route in _routes(get_resolver().url_patterns):
        paths[name].add(route)
    shared = {name: sorted(found) for name, found in paths.items() if len(found) > 1 and name not in ALLOWED}
    assert not shared, f"name each path on its own, or list it in ALLOWED with a reason: {shared}"
    stale = sorted(name for name in ALLOWED if len(paths.get(name, ())) < 2)
    assert not stale, f"no longer shared, drop from ALLOWED: {stale}"
