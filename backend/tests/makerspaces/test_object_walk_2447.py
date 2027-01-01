"""Decision 2447 for addresses that take an object id and name no space: the object of a paused, archived or
moved-out space answers exactly like an id that does not exist, to whoever has nothing to do with that space.

The routes come from the URL configuration, the object behind each from the tenant registry.
"""
import pytest
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APIClient

from apps.apiclients.models_tokens import PersonalAccessToken
from apps.makerspaces.models import Makerspace
from tests.api_r2.test_person_credentials import _manager
from tests.makerspaces import object_walk_support as support
from tests.makerspaces.object_walk_reasons import DEVICE, GLOBAL, REASONS
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes_r2 import _space
from tests.return_helpers import authenticated_client

STATES = {
    "suspended": {"lifecycle_state": "suspended"},
    "archived": {"archived_at": timezone.now()},
    "movedout": {"lifecycle_state": "migrated_out"},
}
HEADERS = ("Content-Type", "WWW-Authenticate", "Cache-Control", "Retry-After", "Location", "Allow", "ETag",
           "Content-Disposition", "Last-Modified")


def _answer(client, method, url):
    cache.clear()  # throttles
    response = getattr(client, method)(url, None if method == "get" else {}, format="json")
    body = b"" if response.streaming else response.content
    return response.status_code, body, tuple(response.headers.get(name) for name in HEADERS)


def _callers(state):
    manager = _manager(_space("objects-elsewhere-" + state))
    home = Makerspace.objects.get(slug="objects-elsewhere-" + state)
    _token, raw = PersonalAccessToken.issue(user=manager, name="walk", scopes=["staff:read"], makerspace=home,
                                            days=30, mfa_claims={})
    bearer = APIClient()
    bearer.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    callers = {"visitor": APIClient(), "stranger": authenticated_client(user("objects-stranger-" + state)),
               "other manager": authenticated_client(manager), "other manager's token": bearer}
    for client in callers.values():
        client.raise_request_exception = False
    return callers


def _reason(route, name, method):
    if name in REASONS:
        return REASONS[name]
    found = support.selector(route, name, method)
    if found == "resolver global":
        return GLOBAL
    if found == "resolver device_header":
        return DEVICE
    return None


def test_every_address_with_an_id_is_walked_or_named():
    uncovered = sorted({
        f"{name} ({route}): {found}"
        for route, name, _view, methods in support.object_routes() for method in methods
        if _reason(route, name, method) is None
        and isinstance(found := support.selector(route, name, method), str)
    })
    assert not uncovered, "\n".join(uncovered)


@pytest.mark.parametrize("state", STATES)
@pytest.mark.django_db
def test_an_object_of_the_space_looks_like_no_object(state):
    space = _space("objects-" + state)
    build = support.Builder(space, user("objects-owner-" + state))
    walk = []
    for route, name, _view, methods in support.object_routes():
        for method in methods:
            if _reason(route, name, method) is not None:
                continue
            found = support.selector(route, name, method)
            if not isinstance(found, str):
                key, label, field = found
                value = getattr(build.get(label), field)
                walk.append((method, route, support.address(route, key, support.missing_value(value)),
                             support.address(route, key, value)))
    Makerspace.objects.filter(pk=space.pk).update(**STATES[state])
    differ = []
    for who, client in _callers(state).items():
        for method, route, missing_url, real_url in walk:
            missing, real = _answer(client, method, missing_url), _answer(client, method, real_url)
            if real != missing:
                differ.append(f"{who} | {method.upper()} {route[7:]} | missing {missing[0]} {missing[1][:80]!r} | "
                              f"{state} {real[0]} {real[1][:80]!r} | {missing[2] if missing[2] != real[2] else ''}")
    assert len(walk) > 400, len(walk)
    assert not differ, f"{len(differ)} differ\n" + "\n".join(differ)
