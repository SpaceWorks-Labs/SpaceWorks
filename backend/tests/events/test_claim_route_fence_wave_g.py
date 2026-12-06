"""Decision 607: URL policies remain inspectable while dispatch keeps the fence."""
from functools import wraps
from dataclasses import replace
import json

import pytest
from django.urls import get_resolver, path

from apps.accounts.claim_route_guard import validate_claim_route_matrix
from apps.accounts.claim_route_inspection import flatten_claim_routes, handled_methods
from apps.accounts.claim_routes import CLAIM_ROUTES
from apps.encryption.events_admission import is_strict_entry, require_grant, strict_active
from apps.events.runtime_responses import http_dispatch, http_entry

pytestmark = [pytest.mark.area_events, pytest.mark.area_auth]


def event_routes():
    routes, errors = flatten_claim_routes(get_resolver().url_patterns)
    assert errors == []
    found = [route for route in routes if route.callback.__module__.startswith("apps.events.")]
    assert found
    return found


def test_every_events_claim_callback_keeps_standard_wrappers_and_scoped_dispatch():
    routes = event_routes()
    policies = {key: policy for key, policy in CLAIM_ROUTES.items()
                if key[0] in {route.view_name for route in routes}}
    # Use the real mounted callbacks, preserving each policy and every method.
    patterns = [path(route.path.lstrip("/"), route.callback, name=route.view_name) for route in routes]
    inspected = validate_claim_route_matrix(patterns, policies=policies,
        require_all_active=False, check_middleware=False)
    assert len(inspected) == len(routes)
    for route in routes:
        assert is_strict_entry(route.callback.cls.dispatch), route.view_name
        assert handled_methods(route) == {method for name, method in policies if name == route.view_name}
        # A URL module imported after installation calls as_view on scoped dispatch.
        fresh = route.callback.cls.as_view(**route.callback.initkwargs)
        assert handled_methods(replace(route, callback=fresh)) == handled_methods(route)


def test_claim_guard_still_refuses_an_unreviewed_events_callback_wrapper():
    route = next(route for route in event_routes() if route.view_name == "public-event-website-schedule")

    @wraps(route.callback)
    def unreviewed(*args, **kwargs):
        return route.callback(*args, **kwargs)

    with pytest.raises(ValueError) as caught:
        handled_methods(replace(route, callback=unreviewed))
    assert str(caught.value) == "public-event-website-schedule uses an uninspectable callback wrapper"


@pytest.mark.parametrize("decorate", [http_entry, http_dispatch])
def test_copied_http_markers_never_bypass_the_runtime_fence(decorate):
    @decorate
    def original(request):
        return None

    @wraps(original)
    def copied(request):
        require_grant(tenant_id=7)
        pytest.fail("Unadmitted private work ran")

    assert is_strict_entry(copied) is False
    protected = decorate(copied)
    assert is_strict_entry(protected) is True
    response = protected(None)
    assert response.status_code == 500
    assert json.loads(response.content) == {
        "code": "events_admission_required",
        "detail": "Events private access requires matching live admission.",
    }
    assert strict_active() is False
