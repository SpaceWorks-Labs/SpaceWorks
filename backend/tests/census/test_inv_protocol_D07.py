"""Non-DRF protocol mounts for the verbs the four-write-method census does not enumerate (GET, TRACE).

Reuses the exact oauth/docs assertions of `test_protocols_census_D07`; the classification is the same
callback identity test, never a guessed policy. Pinned cases are re-proven by every run.
"""
import inspect

import pytest
from django.test import override_settings

from tests.census.adapters.d07_protocols import assert_oauth_protocol, protocol_keys, protocol_path
from tests.census.guard_census_D07 import no_domain_writes
from tests.census.inv_open_sets_D07 import route_kind
from tests.census.inv_pins_D07 import case_id, select
from tests.census.inventory_census_D07 import answer, operations
from tests.census.test_objects_census_D07 import object_world  # noqa: F401  (module fixture)

pytestmark = [pytest.mark.django_db, pytest.mark.area_tenancy, pytest.mark.inv_protocol]


def kind_of(op):
    from apps.apiclients.urls_tokens import authorize_redirect
    from config.urls import docs_root
    unwrapped = inspect.unwrap(op.callback)
    if op.callback is docs_root:
        return "docs-root"
    if op.callback is authorize_redirect:
        return "oauth-consent"
    if (unwrapped.__module__, unwrapped.__qualname__) == ("apps.apiclients.urls_tokens", "_protocol_view.<locals>.throttled"):
        return "oauth-throttle"
    return None


def eligible():
    covered = protocol_keys()
    return [(op, kind_of(op)) for op in operations(api_only=False)
            if getattr(op.callback, "cls", None) is None and route_kind(op) != "control" and op.key not in covered
            and kind_of(op) is not None]


def ident(item):
    return case_id(item[0])


@pytest.mark.parametrize("op,kind", [pytest.param(op, kind, id=case_id(op)) for op, kind in
                                     select("protocol", eligible(), ident)])
@pytest.mark.parametrize("transport", ["browser", "native"])
def test_non_drf_read_and_trace_protocols_are_exact(op, kind, transport, object_world):
    client = object_world.clients[transport]
    path = protocol_path(op)
    if kind in {"oauth-consent", "oauth-throttle"}:
        with no_domain_writes(route_name=op.bare_name):
            assert_oauth_protocol(client, op, kind, path)
        return
    assert kind == "docs-root"
    with override_settings(CONTROL_PLANE_PROXY=False, CONTROL_PLANE_TUNNEL=False), no_domain_writes(route_name=op.bare_name):
        baseline = client.get(path)
        response = client.generic(op.method, path, REMOTE_ADDR="203.0.113.25")
    assert answer(response) == (200, None)
    assert response["Content-Type"] == "text/html"
    assert response.has_header("Allow") is False
    assert response.content == baseline.content
    assert b"window.location.replace" in response.content
