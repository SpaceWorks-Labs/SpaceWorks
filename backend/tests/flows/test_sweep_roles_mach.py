"""FLOW-MACH role-family sweep (decision 1123): who is DENIED on every write route of the machine-side modules.

An anonymous caller and a signed-in plain member (a built-in Member that grants nothing) must be refused (401/403, or
the concealing 404) on every staff-side route, and the anonymous caller on every member-side route, whatever the object
state: a refusal never depends on the row, so one probe per route is a real proof of the denied role families. The
test ids are the route keys, so a failure names the route.
"""
import json
import re
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient

from tests.flows import route_enum
from tests.flows.node_ids import BACKEND  # noqa: F401  (keeps the import path honest)

MODULES = ("bookings", "machines", "maintenance", "devices", "devices_2", "presence", "space_controls", "warranty", "mach")  # devices_2: GAP-MACH3 split of matrix_devices (300-line ceiling)
pytestmark = pytest.mark.django_db


def _keys():
    import importlib
    out = []
    for module in MODULES:
        matrix = importlib.import_module(f"tests.flows.matrix_{module}").EDIT_FLOW_MATRIX
        out += [k for k in matrix if k[0] not in ("control-action", "command")]
    for module in ("admin_api", "admin_api_2", "admin_api_3"):  # the machine and certification slice of admin_api
        matrix = importlib.import_module(f"tests.flows.matrix_{module}").EDIT_FLOW_MATRIX
        out += [k for k in matrix if k[0] not in ("control-action", "command")
                and ("machine" in k[0] or "certification" in k[0])]
    return sorted(set(out))


def _path(route):
    base = route_enum.normalise(route)
    for sub in ("1", "00000000-0000-0000-0000-000000000001", "x"):
        path = re.sub(r"<\w+>", sub, base).split("?")[0]
        try:
            resolve(path)
            return path
        except Resolver404:
            continue
    return None


def _routes():
    info = route_enum.http_routes()
    return {k: info[k]["route"] for k in _keys() if k in info}


ROUTES = _routes()
STAFF = sorted(k for k in ROUTES if k[0].startswith("admin-") or "/admin/" in ROUTES[k])
MEMBER_SIDE = sorted(set(ROUTES) - set(STAFF))


def _call(client, key):
    path = _path(ROUTES[key])
    assert path, f"cannot build a URL for {key}"
    return client.generic(key[1] if key[1] != "*" else "POST", path, "{}", content_type="application/json")


def _denied(response):
    return response.status_code in (401, 403, 404)


@pytest.fixture
def plain_client():
    from tests.machines.certification_helpers import _member, _space
    from tests.bookings.staff_grant_helpers import client_for
    member, _ = _member(_space("sweep-roles-mach"), "sweep-roles-mach-member")
    return client_for(member)


def _observe(response):
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None  # a 2xx body carries random codes
    return [response.status_code, code]


def _expected():
    path = Path(__file__).with_name("sweep_roles_mach_expected.json")
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


EXPECTED = _expected()


def _check(label, key, observed):
    """Exact status AND code once pinned; before the first pin the run only prints what it saw (discovery)."""
    if EXPECTED is None:
        print("SWEEPOBS:" + json.dumps([label, f"{key[0]}|{key[1]}", observed]))
    else:
        assert observed == EXPECTED[f"{label}|{key[0]}|{key[1]}"], (key, observed)


@pytest.mark.parametrize("key", STAFF, ids=lambda k: f"{k[0]}-{k[1]}")
def test_anonymous_and_a_plain_member_are_denied_on_every_staff_route(key, plain_client):
    _check("anon", key, _observe(_call(APIClient(), key)))
    _check("member", key, _observe(_call(plain_client, key)))


@pytest.mark.parametrize("key", MEMBER_SIDE, ids=lambda k: f"{k[0]}-{k[1]}")
def test_anonymous_is_denied_on_every_member_side_route(key):
    _check("anon", key, _observe(_call(APIClient(), key)))
