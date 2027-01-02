"""Decision 2447: to a stranger, a paused, archived or moved-out space answers exactly like a missing one.

Walks every registered API route with a space or an event in its address, so a new route is covered by itself.
Status, code and body are compared; the number of queries is not (`test_space_relation_routes_r2` holds that for
the routes it names). A hidden space (#192) is not walked: hiding is a directory switch, never authorization, and
its slug routes keep serving it.
"""
import re
import uuid

import pytest
from django.core.cache import cache
from django.urls import get_resolver
from django.utils import timezone
from rest_framework.test import APIClient

from apps.makerspaces.models import Makerspace
from tests.events.checkin_helpers import make_event
from tests.makerspaces.test_membership_j1 import user
from tests.makerspaces.test_space_relation_routes_r2 import _space
from tests.return_helpers import authenticated_client

MISSING = 2147483647
STATES = {
    "archived": {"archived_at": timezone.now()},
    "suspended": {"lifecycle_state": "suspended"},
    "movedout": {"lifecycle_state": "migrated_out"},
}
ADDRESSED = re.compile(r"makerspace_id>|makerspace_slug>|public_code>|events?/<|<slug:slug>")
#: Text values a route accepts, so that the word itself is not what gets refused.
WORDS = {"form_key": "registration", "report_key": "inventory"}
EXCEPTIONS = {
    # The one page whose purpose is to tell a visitor that a space is paused or archived.
    "public-makerspace-availability": "answers the state of a paused or archived space by design",
}


def _routes(patterns=None, prefix=""):
    for entry in get_resolver().url_patterns if patterns is None else patterns:
        route = prefix + str(entry.pattern)
        if hasattr(entry, "url_patterns"):
            yield from _routes(entry.url_patterns, route)
        else:
            yield route, entry


def _address(route, space, event, exists):
    """The address of a real or a missing space; an event id stays real where the space alone differs."""
    spaced = "<int:makerspace_id>" in route or "makerspace_slug>" in route or "<slug:slug>" in route

    def value(match):
        kind, name = match.group(1), match.group(2)
        if name == "makerspace_id":
            return str(space.pk if exists else MISSING)
        if name in ("makerspace_slug", "slug"):
            return space.slug if exists else "no-such-space"
        if name == "public_code":
            return space.public_code if exists else "ZZZZZZ"
        if kind == "uuid" or "token" in name:
            return str(event.public_token if exists or spaced else uuid.uuid4())
        if kind == "int":
            return str(event.pk if exists or spaced else MISSING)
        return WORDS.get(name, "x")
    return "/" + re.sub(r"<(?:(\w+):)?(\w+)>", value, route)


def _answer(client, method, url):
    cache.clear()  # throttles
    response = getattr(client, method)(url, None if method == "get" else {}, format="json")
    return response.status_code, b"" if response.streaming else response.content


@pytest.mark.parametrize("who", ["stranger", "visitor"])
@pytest.mark.parametrize("state", STATES)
@pytest.mark.django_db
def test_a_stranger_cannot_tell_the_space_from_a_missing_one(state, who):
    space = _space("walk-" + state)
    event = make_event(space)
    Makerspace.objects.filter(pk=space.pk).update(**STATES[state])
    space.refresh_from_db()
    client = authenticated_client(user("walk-stranger-" + state)) if who == "stranger" else APIClient()
    walked, differ = 0, []
    for route, entry in _routes():
        view = getattr(entry.callback, "cls", None)
        if not route.startswith("api/v1") or not ADDRESSED.search(route) or view is None or entry.name in EXCEPTIONS:
            continue
        for method in (m for m in ("get", "post", "put", "patch", "delete") if hasattr(view, m)):
            missing = _answer(client, method, _address(route, space, event, False))
            real = _answer(client, method, _address(route, space, event, True))
            walked += 1
            if real != missing:
                differ.append(f"{method.upper()} {route} missing={missing[0]} {missing[1][:90]!r} "
                              f"{state}={real[0]} {real[1][:90]!r}")
    assert walked > 1000, walked
    assert not differ, "\n".join(differ)
