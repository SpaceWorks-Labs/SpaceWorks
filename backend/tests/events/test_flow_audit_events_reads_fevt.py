"""Flow audit 1.0.0 (lane FLOW-EVENTS): admission / encryption / empty-state reads must never 500.

Every GET route of `events`, `id_programmes` and `card_designs` is called as a space manager, as a plain member and
anonymous, once with a real event id and once with a missing id. A 5xx is an unhandled exception; a 4xx is a refusal.
"""
import re
import uuid

import pytest
from django.urls import get_resolver

from tests.events.collab_helpers import client_for
from tests.events.orders_helpers import ticketed_event, verified
from tests.flows.route_enum import _walk

pytestmark = pytest.mark.django_db

MINE = ("apps.events.", "apps.id_programmes.", "apps.card_designs.")
_CONV = re.compile(r"<(?:(\w+):)?(\w+)>")
_GROUP = re.compile(r"\(\?P<(\w+)>[^)]*\)")


def _fill(route, *, space_id, event_id):
    def one(name, conv):
        if name.startswith("makerspace"):
            return str(space_id)
        if conv == "uuid":
            return str(uuid.UUID(int=event_id))
        if conv in ("str", "slug", "path") or (conv is None and not name.endswith(("id", "pk"))):
            return "x"
        return str(event_id)
    out = _GROUP.sub(lambda m: one(m.group(1), None), route)
    out = _CONV.sub(lambda m: one(m.group(2), m.group(1)), out)
    return "/" + out.replace("^", "").replace("$", "").replace("\\Z", "").lstrip("/")


def _get_routes():
    seen = {}
    for route, _name, callback in _walk(get_resolver().url_patterns):
        cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        module = getattr(cls or callback, "__module__", "") or ""
        actions = getattr(callback, "actions", None)
        gets = ("get" in actions) if actions else bool(cls and hasattr(cls, "get"))
        if module.startswith(MINE) and gets and "(?P<format>" not in route:
            seen[route] = module
    return sorted(seen)


def test_no_events_family_read_returns_a_5xx_for_any_caller_or_id():
    space, event, staff, _ticket = ticketed_event(amount=10, capacity=5)
    member = verified("sweep-member")
    clients = {"manager": client_for(staff), "member": client_for(member)}
    clients["member"].raise_request_exception = False
    clients["manager"].raise_request_exception = False
    from rest_framework.test import APIClient
    anon = APIClient(raise_request_exception=False)
    clients["anon"] = anon
    broken = []
    routes = _get_routes()
    assert len(routes) > 150
    for route in routes:
        for event_id in (event.pk, 999999):
            url = _fill(route, space_id=space.pk, event_id=event_id)
            for who, client in clients.items():
                try:
                    status = client.get(url).status_code
                except Exception as exc:  # noqa: BLE001 - an exception here is the defect being hunted
                    status = f"EXC {type(exc).__name__}: {str(exc)[:80]}"
                if status == "" or isinstance(status, str) or status >= 500:
                    broken.append(f"{who} GET {url} -> {status}")
    assert not broken, "\n".join(broken[:60])
