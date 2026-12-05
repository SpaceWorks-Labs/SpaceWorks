"""Prevent discovery from hiding aliases, custom verbs or decorated functions."""
from types import SimpleNamespace

import pytest
from django.urls import include, path
from django.views.decorators.http import require_http_methods

from tests.census import route_inventory_census_D11 as inventory

pytestmark = pytest.mark.area_audit


def test_discovery_preserves_namespaces_aliases_custom_verbs_and_ambiguous_functions(monkeypatch):
    class Writer:
        http_method_names = ("get", "post", "link", "trace")
        get = post = link = trace = lambda self: None

    def view(request):
        raise AssertionError("Discovery must never dispatch a request")

    view.cls = Writer

    @require_http_methods(["GET", "DELETE"])
    def decorated(request):
        raise AssertionError("Discovery must never dispatch a request")

    def ambiguous(request):
        raise AssertionError("Undeclared function views require explicit classification")

    patterns = [
        path("a/", include(([path("write", view, name="write")], "test"), namespace="a")),
        path("b/write", view, name="write"),
        path("alias/write", view, name="write"),
        path("decorated", decorated, name="decorated"),
        path("unknown", ambiguous),
    ]
    inventory.routes.cache_clear()
    try:
        monkeypatch.setattr(inventory, "get_resolver", lambda: SimpleNamespace(url_patterns=patterns))
        actual = inventory.routes()
        assert [(row.template, row.name, row.method, row.declared) for row in actual] == [
            ("a/write", "a:write", "LINK", True), ("a/write", "a:write", "POST", True),
            ("b/write", "write", "LINK", True), ("b/write", "write", "POST", True),
            ("alias/write", "write", "LINK", True), ("alias/write", "write", "POST", True),
            ("decorated", "decorated", "DELETE", True),
            ("unknown", "<unnamed>", "DELETE", False), ("unknown", "<unnamed>", "PATCH", False),
            ("unknown", "<unnamed>", "POST", False), ("unknown", "<unnamed>", "PUT", False),
        ]
        assert len({row.identity for row in actual}) == 11
        assert len({row.key for row in actual}) == 9  # Same-name aliases remain separate obligations.
    finally:
        inventory.routes.cache_clear()


def test_router_method_map_and_declared_function_methods_are_not_dropped():
    callback = SimpleNamespace(actions={"get": "list", "post": "create", "delete": "destroy"})
    assert inventory.methods(callback) == ({"get", "post", "delete"}, True)
    # Django's require_POST uses the same wrapper contract as require_http_methods.
    @require_http_methods(["POST"])
    def callback(request):
        raise AssertionError("No dispatch")
    assert inventory.methods(callback) == ({"post"}, True)
