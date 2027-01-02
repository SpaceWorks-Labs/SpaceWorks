"""EVT-ROLES role and tenancy sweep over the events routes keyed by a SUB-OBJECT id (decisions 733, 1069, 1168, 1171).

The EVT-GAP-A sweep (``test_sweep_events.py``) sends fake sub-object ids, so a plain member, a machine manager and the own
manager all see the same 404 and the role rule is invisible. This sweep builds the REAL round, team, award, card, ... in
``evtr_world`` and asserts, per route, with exact pins AND the invariants together:
* anonymous              401 (the code is pinned: not_authenticated or authentication_required);
* machine manager        403 permission_denied (staff standing, no event action);
* plain member           a refusal (403/404), identical for the real and a missing SUB-OBJECT (``member``) and for the
                         real and a missing EVENT (``member_event``): no id oracle, decision 733;
* foreign space manager  404 not_found for the real ids and for missing ids (foreign equals missing);
* own space manager      (a MEMBER route: the owning borrower; the foreign actor a member of B who meets the same answer for a real and a
                         missing SUB-OBJECT in the real event) never refused (not 401/403/404), so every 404 above is not vacuous.
A route that violates an invariant lives in ``sweep_events_sub_known.json`` with a reason and must STILL violate it (strict
xfail). Discovery (``SWEEP_SUB_DISCOVER=1``) only prints EVTRSUB lines and must never run in CI. ``unbuilt`` routes in the
pin file are reported, never silently dropped, and are asserted to still be unbuildable.
"""
import json
import os
import re
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve
from rest_framework.test import APIClient

from tests.flows import route_enum
from tests.flows.evtr_world import World

pytestmark = pytest.mark.django_db
HERE = Path(__file__).parent
MISSING = 999999991
OP = "33333333-3333-4333-8333-333333333333"
# Opt-in only. The warm test runner cannot forward env vars, so a local, untracked flag file is the same opt-in.
DISCOVER = os.environ.get("SWEEP_SUB_DISCOVER") == "1" or (HERE / ".sweep_sub_discover").exists()
if DISCOVER and os.environ.get("FLOW_GUARD_RELEASE") == "1":  # a leftover flag must never empty the release gate (1235)
    raise RuntimeError("sweep discovery mode is on (env var or flag file) under FLOW_GUARD_RELEASE=1; remove it")
TARGETS = [tuple(t) for t in json.loads((HERE / "sweep_events_sub_targets.json").read_text(encoding="utf-8"))]
_PINS = json.loads((HERE / "sweep_events_sub_expected.json").read_text(encoding="utf-8")) if not DISCOVER else {}
PINS, UNBUILT = _PINS.get("pins", {}), _PINS.get("unbuilt", {})
KNOWN = json.loads((HERE / "sweep_events_sub_known.json").read_text(encoding="utf-8"))
ROUTES = {k: v["route"] for k, v in route_enum.http_routes().items() if k in set(TARGETS)}
BUILDABLE = [k for k in sorted(ROUTES) if DISCOVER or f"{k[0]}|{k[1]}" not in UNBUILT]
LABELS = ("anon", "machine", "member", "member_sub", "member_missing", "foreign", "missing", "own")
# The one actor allowed on these routes is the invited space's manager (space B), so space C is the foreign one.
INVITEE_ROUTES = {"admin-event-series-collaboration-respond"}
EVENT_LEVEL = ("pk", "event_id", "makerspace_id", "makerspace_slug", "public_token")


def _path(route, values):
    path = re.sub(r"<(\w+)>", lambda m: str(values[m.group(1)]), route).split("?")[0]
    try:
        resolve(path)
    except Resolver404:
        return None
    return path


def _client(user):
    """A recently re-authenticated session, so a reauth-gated route refuses on ROLE and never on a stale session."""
    from tests.accounts.reauth_helpers import force_recent_authenticate
    client = APIClient()
    if user is not None:
        force_recent_authenticate(client, user)
    return client


def _sub_params(route):
    """The sub-object ids of a route (the event-level ones are what the existing sweep already varies)."""
    names = re.findall(r"<(\w+)>", route)
    sub = [n for n in names if n not in EVENT_LEVEL]
    return sub or (["pk"] if "/events/<pk>" not in route and "/event-series/<pk>" not in route else [])


def _call(client, verb, path):
    response = client.generic(verb, path, "{}", content_type="application/json")
    data = getattr(response, "data", None)
    if isinstance(data, dict) and data.get("code") == "invalid_idempotency_key":
        response = client.generic(verb, path, json.dumps({"operation_id": OP}), content_type="application/json",
                                  HTTP_IDEMPOTENCY_KEY=OP)
        data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None  # a 2xx code is payload
    return [response.status_code, code]


def observe(key):
    return _observe(key)


def _observe(key):
    """{label: [status, code]} for one route in a fresh world, or {"unbuilt": param}."""
    world = World()
    route = ROUTES[key]
    ids, missing_param = world.ids(route)
    if ids is None:
        return {"unbuilt": missing_param, "why": world.errors}
    sub = {k: (MISSING if isinstance(v, int) else v) for k, v in ids.items() if k in _sub_params(route)}
    member_route = is_member_route(key)
    gone = {k: (MISSING if isinstance(v, int) else v) for k, v in ids.items()}
    gone["makerspace_slug"] = "no-such-space"
    paths = {"real": _path(route, ids), "sub": _path(route, {**ids, **sub}), "gone": _path(route, gone)}
    assert all(paths.values()), f"cannot build a URL for {key}: {route}"
    own, foreign, plain, machine = world.own, world.foreign, world.plain, world.machine
    if key[0] in INVITEE_ROUTES:
        own, foreign, plain, machine = world.foreign, world.outsider, world.plain_b, world.machine_b
    if member_route:  # the owner is the borrower, the foreign actor a member of space B
        own, foreign, plain = world.borrower(), world.foreign_member, world.peer
    call = lambda user, path: _call(_client(user), key[1], paths[path])  # noqa: E731
    out = {"anon": call(None, "real"), "machine": call(machine, "real"), "member": call(plain, "real"),
           "member_sub": call(plain, "sub"), "member_missing": call(plain, "gone"),
           "foreign": call(foreign, "real"),
           "missing": call(foreign, "sub" if member_route else "gone"), "own": call(own, "real")}
    if is_member_route(key):
        del out["machine"]  # a member route has no staff action to lack
    return out


def is_member_route(key):
    return "/api/v1/member/" in ROUTES[key]


def violations(obs):
    """The invariants a route breaks (the first field of the keys of sweep_events_sub_known.json)."""
    bad = []
    if obs["anon"][0] != 401:
        bad.append("anon")
    if "machine" not in obs:  # a member route: only the object invariants apply (a peer may legitimately act: join)
        return bad + [name for name, broke in (
            ("foreign", not (obs["foreign"] == obs["missing"] and obs["foreign"][0] in (403, 404))),
            ("own", obs["own"][0] in (401, 403, 404))) if broke]
    if obs["machine"] != [403, "permission_denied"]:
        bad.append("machine")
    if obs["member"][0] not in (403, 404) or obs["member"] != obs["member_sub"]:
        bad.append("member")  # a refusal that differs for a real and a missing SUB-OBJECT is an id oracle (733)
    if obs["member"] != obs["member_missing"]:
        bad.append("member_event")  # 403 for a real event and 404 for a missing one: the event id is an oracle (733)
    if not (obs["foreign"] == obs["missing"] == [404, "not_found"]):
        bad.append("foreign")
    if obs["own"][0] in (401, 403, 404):
        bad.append("own")
    return bad


def _name(key):
    return f"{key[0]}|{key[1]}"


@pytest.mark.parametrize("key", BUILDABLE, ids=lambda k: f"{k[0]}-{k[1]}")
def test_sub_object_route_roles_and_tenancy(key):
    obs = observe(key)
    if DISCOVER:
        print("EVTRSUB:" + json.dumps([_name(key), ROUTES[key], obs]))
        return
    assert "unbuilt" not in obs, (key, obs)
    expected = PINS[_name(key)]
    if key == ("member-event-calendar-feed", "DELETE"):
        # Locked-tenant pre-admission conceals inaccessible and absent targets before revocation.
        expected = {**expected, **{label: [404, "not_found"] for label in ("foreign", "missing", "member_missing")}}
    assert obs == expected, (key, obs)
    broken = set(violations(obs))
    known = {k.split("|", 2)[0] for k in KNOWN if k.split("|", 2)[1:] == [key[0], key[1]]}
    assert broken == known, (f"{key}: invariants broken {sorted(broken)} but reviewed exceptions are {sorted(known)} "
                             "(an exception must still be a violation: remove a fixed one from the known file)")


@pytest.mark.parametrize("name", sorted(UNBUILT), ids=str)
def test_unbuilt_route_is_still_unbuildable_and_reported(name):
    key = tuple(name.split("|"))
    assert key in ROUTES, f"{name} is no longer a route; remove it from the pin file"
    assert "unbuilt" in observe(key), f"{name} can now be built: pin it"


def test_every_target_is_pinned_or_reported_unbuilt():
    if DISCOVER:
        return
    names = {_name(k) for k in TARGETS}
    assert names == set(PINS) | set(UNBUILT), sorted(names ^ (set(PINS) | set(UNBUILT)))


def test_carried_citations_still_qualify():
    """Cells cited to the EVT-GAP-A sweep (evtr_evidence.CARRIED) must still satisfy the rule they were promoted under."""
    if DISCOVER:
        return
    from tests.flows import test_sweep_events as old
    carried = json.loads((HERE / "sweep_events_sub_carried.json").read_text(encoding="utf-8"))
    for name, method in carried["roles"]:
        assert (name, method) in old.STAFF, f"{name} is no longer in the EVT-GAP-A staff roles sweep"
        obs = {label: old.EXPECTED[f"{label}|{name}|{method}"] for label in ("anon", "member", "machine")}
        # The exact per-route answers are pinned in sweep_events_expected.json; this only re-checks the promotion rule.
        # A plain member is refused under one of two decided contracts: event_authority's missing-id 404 (733/1204), or
        # the uniform 403 surface_policy gives every caller without standing on event-ID staff routes (506/625).
        assert tuple(obs["anon"][:2]) == (401, "not_authenticated"), (name, obs)
        assert tuple(obs["member"][:2]) in {(404, "not_found"), (403, "permission_denied")}, (name, obs)
        assert tuple(obs["machine"][:2]) == (403, "permission_denied"), (name, obs)
        assert not any(f"{label}|{name}|{method}" in old.KNOWN for label in obs), name
    for name, method in carried["tenancy"]:
        assert (name, method) in [k for k in old.STAFF if old._scoped(k)], f"{name} is no longer in the tenancy sweep"
        real, gone, own = (old.EXPECTED[f"{label}|{name}|{method}"] for label in ("foreign", "missing", "own"))
        assert real == gone and real[0] == 404 and own[0] != 404, (name, real, gone, own)
        assert f"tenancy|{name}|{method}" not in old.KNOWN, name


def test_matrix_cites_only_routes_this_sweep_pins():
    """Every matrix cell that cites this sweep names a parametrize id that exists (the guard checks files, not ids)."""
    if DISCOVER:
        return
    from tests.flows import guard_core
    ids = {f"{k[0]}-{k[1]}" for k in BUILDABLE}
    prefix = "tests/flows/test_sweep_events_sub.py::test_sub_object_route_roles_and_tenancy["
    registry = guard_core.load_registry()[0]
    cited = {n[len(prefix):-1] for e in registry.values() for cell in ("roles", "tenancy") if e[cell] != "UNCOVERED"
             for n in e[cell] if n.startswith(prefix)}
    assert cited <= ids, sorted(cited - ids)
