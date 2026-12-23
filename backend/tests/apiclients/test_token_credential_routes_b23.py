"""A personal or OAuth token never reaches a route that mints or changes a credential (backend-B23 F1).

The second test reads the whole API schema, so a new staff route that takes or returns a
secret cannot be added without either closing it to tokens or saying here why it is safe.
"""
import json
import re

import pytest
from django.urls import get_resolver
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.accounts.constants import STAFF_API_PATH_PREFIXES
from apps.accounts.surface_policy import PLATFORM_ROUTES
from apps.apiclients import person_credential_routes as routes
from apps.apiclients import person_scopes

SECRET_SHAPED = re.compile(r"secret|password|api_key|private_key|(^|_)pin$|(^|_)token$|webhook_url$|claim_url|invite_url|feed_url")
# Fields that match the shape above but make no lasting credential.
NOT_A_CREDENTIAL = {
    "token": "presented to be checked (a guest pass or ticket scan)",
    "checkin_token": "an attendee's existing check-in code, read or presented at the door",
    "lease_token": "the offline roster's own lease, bound to the staff session",
    "preview_token": "names one import preview for its commit",
    "publication_token": "names one page preview for publishing",
    "colour_token": "a design colour name",
    "public_token": "the public address of a page, not a secret",
    "clear_token": "names one consumable clear-down",
    "photo_token": "names one evidence upload",
    "camera_feed_url": "where a space's camera is watched; staff type it in as an ordinary setting",
    "current_password": "proves the person; sent only to routes closed by name",
}
REDEEM = {"token": NOT_A_CREDENTIAL["token"]}


def _admit(path, name, method="post", body=None, fmt="json"):
    factory = APIRequestFactory()
    make = getattr(factory, method)
    raw = make(path, body, format=fmt) if body is not None else make(path)
    raw.resolver_match = type("Match", (), {"url_name": name})()
    request = Request(raw, parsers=[JSONParser(), MultiPartParser()])
    person_scopes.admit(request, {"staff:read", "staff:write"}, 1)
    return request


@pytest.mark.parametrize("name", [
    "admin-adapter-credentials", "admin-notification-destination-rotate-secret", "admin-adapter-webhook-rotate",
    "admin-device-enrollment-create", "admin-event-check-in-station-rotate", "admin-event-check-in-station-reveal",
    "admin-member-claim-code-list-create", "admin-user-reset-password", "admin-kiosk-station-list-create",
])
def test_a_staff_token_is_refused_on_credential_routes(name):
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspace/1/thing", name)


@pytest.mark.parametrize("fmt", ["json", "multipart"])
def test_a_staff_token_cannot_set_a_secret_on_a_settings_route(fmt):
    with pytest.raises(PermissionDenied, match="sign-in, security or credential"):
        _admit("/api/v1/admin/makerspaces/1", "admin-makerspace-detail", "patch", {"smtp_password": "x"}, fmt)


def test_an_ordinary_body_is_still_readable_after_the_check(monkeypatch):
    monkeypatch.setattr("apps.makerspaces.origin_scope_routes.request_route_targets",
                        lambda request: ("", [1], False, True))
    request = _admit("/api/v1/admin/makerspaces/1", "admin-makerspace-detail", "patch", {"name": "New"})
    assert request.data == {"name": "New"}


def _fields(node, components, seen, out):
    if isinstance(node, dict):
        if "$ref" in node:
            key = node["$ref"].rsplit("/", 1)[1]
            if key not in seen:
                seen.add(key)
                _fields(components[key], components, seen, out)
        for key, value in node.items():
            if key == "properties":
                out.update(name for name, spec in value.items() if not spec.get("readOnly"))
            _fields(value, components, seen, out)
    elif isinstance(node, list):
        for value in node:
            _fields(value, components, seen, out)
    return out


def _route_names():
    def visit(patterns, prefix=""):
        for pattern in patterns:
            route = prefix + str(pattern.pattern)
            if hasattr(pattern, "url_patterns"):
                yield from visit(pattern.url_patterns, route)
            else:
                yield "/" + re.sub(r"<[^>]+>", "{}", route).replace("^", "").replace("$", ""), pattern.name
    return dict(visit(get_resolver().url_patterns))


def test_no_staff_route_lets_a_token_take_or_receive_a_secret():
    schema = SchemaGenerator().get_schema(request=None, public=True)
    components, names = schema["components"]["schemas"], _route_names()
    unnamed, open_routes = [], []
    for path, operations in schema["paths"].items():
        if not path.startswith(STAFF_API_PATH_PREFIXES) or path.startswith("/api/v1/admin/platform/"):
            continue
        name = names.get(re.sub(r"\{[^}]+\}", "{}", path))
        if name is None:
            unnamed.append(path)
            continue
        for method, operation in operations.items():
            write = method not in ("get", "head", "options")
            if name in PLATFORM_ROUTES or routes.named(path, name, write=write):
                continue
            sent = _fields(operation.get("requestBody", {}), components, set(), set()) if write else set()
            got = _fields(operation.get("responses", {}), components, set(), set())
            bad = {f for f in sent if SECRET_SHAPED.search(f)} - routes.SECRET_BODY_FIELDS - set(NOT_A_CREDENTIAL)
            bad |= {f for f in got if SECRET_SHAPED.search(f) and f not in NOT_A_CREDENTIAL
                    # a settings route echoes its write-only secrets blank
                    and f not in routes.SECRET_BODY_FIELDS and not f.startswith("has_") and not f.endswith("_set")}
            if bad:
                open_routes.append(f"{method.upper()} {name} {sorted(bad)}")
    assert not unnamed, json.dumps(unnamed, indent=1)
    assert not open_routes, "Close these to tokens in person_credential_routes, or explain the field:\n" + "\n".join(open_routes)
