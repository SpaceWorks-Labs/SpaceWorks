"""EVT-GAP-A role-family and tenancy sweep over every events write route (decisions 1094, 1123, 1150).

One world per route (rolled back after): space A has a published event and a series, space B is a second space.
* roles   -- anonymous, a plain Member and a machine-manager staff row (no event action) are refused on every
             staff-side route; anonymous on every member-side route. Public/token routes are recorded, not asserted.
* tenancy -- space B's Space Manager sends the SAME request with space A's ids and with missing ids: the two answers
             must be identical (status and code, no existence oracle, decision 733). `own` is the positive control:
             space A's own manager, or the assigned judge on owner-only recuse and skip routes, so a vacuous 404 is visible.
Observations are pinned in sweep_events_expected.json (exact status AND code). CHECK MODE (the default, and the only mode
CI runs) asserts BOTH the pin AND the invariant: a denied label must be a refusal (401/403/404) and a foreign id must answer
exactly like a missing id. A reviewed exception lives in sweep_events_known.json with a reason; it is asserted to STILL be a
violation (strict xfail semantics), so fixing the route fails the test until the exception is removed. Discovery
(SWEEP_DISCOVER=1) only prints SWEEPOBS lines and must never run in CI.
"""
import json
import os
import re
from datetime import time
from pathlib import Path

import pytest
from django.urls import Resolver404, resolve
from django.utils import timezone
from rest_framework.test import APIClient

from tests.flows import route_enum

pytestmark = pytest.mark.django_db
MISSING = 999999991
_SKIP = ("control-action", "command")
_ASSIGNED_JUDGE_ROUTES = {
    ("events-programme-admin-judge-assignments-recuse", "POST"),
    ("events-programme-admin-judge-assignments-skip", "POST"),
}


_PROGRAMME_FIRST_ROUTES = {("events-programme-admin-results-preview", "POST")}


def _keys():
    import importlib
    import pkgutil
    out = []
    for mod in sorted(m.name for m in pkgutil.iter_modules([str(Path(__file__).parent)])):
        if mod.startswith("matrix_events"):
            out += [k for k in importlib.import_module(f"tests.flows.{mod}").EDIT_FLOW_MATRIX if k[0] not in _SKIP]
    return sorted(out)


def _routes():
    info = route_enum.http_routes()
    return {k: info[k]["route"] for k in _keys() if k in info}


ROUTES = _routes()
STAFF = sorted(k for k in ROUTES if "/admin/" in ROUTES[k] or k[0].startswith("admin-"))
OTHER = sorted(set(ROUTES) - set(STAFF))
EXPECTED_FILE = Path(__file__).with_name("sweep_events_expected.json")
# The warm test runner cannot forward env vars, so a local, untracked flag file is the same opt-in.
DISCOVER = os.environ.get("SWEEP_DISCOVER") == "1" or Path(__file__).with_name(".sweep_discover").exists()
if DISCOVER and os.environ.get("FLOW_GUARD_RELEASE") == "1":  # a leftover flag must never empty the release gate (1235)
    raise RuntimeError("sweep discovery mode is on (env var or flag file) under FLOW_GUARD_RELEASE=1; remove it")
EXPECTED = None if DISCOVER else json.loads(EXPECTED_FILE.read_text(encoding="utf-8"))  # a missing pin is an error
KNOWN = json.loads(Path(__file__).with_name("sweep_events_known.json").read_text(encoding="utf-8"))
REFUSALS = (401, 403, 404)


def _world():
    from apps.events.models_series import EventSeries
    from apps.makerspaces.capabilities import FEATURE_DEFINITIONS
    from tests.account_split.sweep_g2_helpers import staff_user
    from tests.events.ticketing_helpers import event_space, open_event
    feats = sorted({d.key for d in FEATURE_DEFINITIONS if d.key.startswith(("events.", "charges."))})
    spaces = []
    for slug in ("sweepev-a", "sweepev-b"):
        space = event_space(slug)
        space.enabled_features = sorted(set(space.enabled_features) | set(feats))
        space.save(update_fields=["enabled_features"])
        spaces.append(space)
    a, b = spaces
    event = open_event(a)
    series = EventSeries.objects.create(
        makerspace=a, title="Sweep series", recurrence_timezone="UTC", dtstart_local_date=timezone.now().date(),
        dtstart_local_time=time(10), recurrence_rule="FREQ=WEEKLY;COUNT=2", duration_minutes=60)
    return {"a": a, "b": b, "event": event, "series": series,
            "own": staff_user(a, "sweepev-own"), "foreign": staff_user(b, "sweepev-foreign"),
            "member": staff_user(a, "sweepev-member", staff_role="custom"),
            "machine": staff_user(a, "sweepev-machine", staff_role="machine_manager")}


def _judge_assignment(world):
    from apps.events.contributions.models import EventGrantEntitlement, EventRoleAssignment
    from apps.events.hackathons.admission_models import HackathonConfig
    from apps.events.judging.models_definitions import JudgingRound
    from apps.events.models import EventStaffGrant
    from tests.events.checkin_helpers import make_member
    from tests.events.judging_world_cx11a_a2 import assignment, extra_snapshot, open_round

    event, space, manager = world["event"], world["a"], world["own"]
    HackathonConfig.objects.create(event=event, enabled=True, attendance_required=False)
    judge = make_member(space, username="sweepev-judge")
    role = EventRoleAssignment.objects.create(
        event=event, makerspace=space, member=judge, role="judge", state="approved", approved_by=manager)
    grant = EventStaffGrant.objects.create(
        event=event, makerspace=space, user=judge, granted_by=manager, permissions=["judge"])
    EventGrantEntitlement.objects.create(event=event, makerspace=space, grant=grant,
        source_kind="role", role_assignment=role, permissions=["judge"], created_by=manager)
    round_ = JudgingRound.objects.create(event=event, key="sweep-judging", mode="weighted_1_5")
    rows = {"event": event, "space": space, "round": round_}
    rows["snapshot"] = extra_snapshot(rows)
    return assignment(rows, open_round(rows), role)


def _ids(key, world):
    route = ROUTES[key]
    series = "series" in route.split("<")[0] or "series" in key[0]
    return {"pk": world["series"].pk if series and "/events/<pk>" not in route else world["event"].pk,
            "event_id": world["event"].pk, "series_id": world["series"].pk,
            "makerspace_id": world["a"].pk, "makerspace_slug": world["a"].slug,
            "public_token": world["event"].public_token}


def _path(key, values):
    base = route_enum.normalise(ROUTES[key])
    for fallback in ("1", "00000000-0000-0000-0000-000000000001", "x"):
        path = re.sub(r"<(\w+)>", lambda m: str(values.get(m.group(1), fallback)), base).split("?")[0]
        try:
            resolve(path)
            return path
        except Resolver404:
            continue
    return None


def _scoped(key):
    return bool(re.search(r"<(pk|event_id|series_id|makerspace_id)>", ROUTES[key]))


def _call(client, key, values):
    path = _path(key, values)
    assert path, f"cannot build a URL for {key}"
    verb = key[1] if key[1] != "*" else "POST"
    response = client.generic(verb, path, "{}", content_type="application/json")
    data = getattr(response, "data", None)
    if isinstance(data, dict) and data.get("code") == "invalid_idempotency_key":
        # programme commands bind Idempotency-Key to body.operation_id: resend in that shape
        op = "33333333-3333-4333-8333-333333333333"
        response = client.generic(verb, path, json.dumps({"operation_id": op}), content_type="application/json",
                                  HTTP_IDEMPOTENCY_KEY=op)
    data = getattr(response, "data", None)
    code = data.get("code") if isinstance(data, dict) and response.status_code >= 400 else None  # a 2xx "code" is a payload field
    return [response.status_code, code]


def _client(user):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def _pinned(key, observed):
    """Every label of one test against its pinned row; a failure prints all differing answers in row format."""
    if DISCOVER:
        return
    rows = {f"{label}|{key[0]}|{key[1]}": answer for label, answer in observed.items()}
    wrong = [f'"{name}": {json.dumps(answer)},  # pinned: {json.dumps(EXPECTED.get(name, "no row"))}'
             for name, answer in rows.items() if EXPECTED.get(name) != answer]
    if wrong:
        pytest.fail("sweep_events_expected.json differs; observed rows:\n" + "\n".join(wrong), pytrace=False)


def _check(label, key, observed, refusal=True):
    name = f"{label}|{key[0]}|{key[1]}"
    if DISCOVER:
        print("SWEEPOBS:" + json.dumps([name, ROUTES[key], observed]))
        return
    if refusal and name in KNOWN:  # strict xfail: the reviewed exception must still be a violation
        assert observed[0] not in REFUSALS, f"{name} now refuses ({observed}); remove it from sweep_events_known.json"
    elif refusal:
        assert observed[0] in REFUSALS, f"{name} is not refused: {observed}"


@pytest.mark.parametrize("key", STAFF, ids=lambda k: f"{k[0]}-{k[1]}")
def test_roles_sweep_staff_route(key):
    w = _world()
    ids = _ids(key, w)
    observed = {label: _call(_client(user), key, ids)
                for label, user in (("anon", None), ("member", w["member"]), ("machine", w["machine"]))}
    _pinned(key, observed)
    for label, answer in observed.items():
        _check(label, key, answer)


@pytest.mark.parametrize("key", OTHER, ids=lambda k: f"{k[0]}-{k[1]}")
def test_roles_sweep_member_or_public_route(key):
    w = _world()
    answer = _call(_client(None), key, _ids(key, w))
    _pinned(key, {"anon": answer})
    _check("anon", key, answer)


@pytest.mark.parametrize("key", [k for k in STAFF if _scoped(k)], ids=lambda k: f"{k[0]}-{k[1]}")
def test_tenancy_sweep_foreign_id_equals_missing_id(key):
    w = _world()
    ids = _ids(key, w)
    own = w["own"]
    if key in _ASSIGNED_JUDGE_ROUTES:
        assignment = _judge_assignment(w)
        ids["assignment_id"] = assignment.pk
        own = assignment.judge_role_assignment.member
    if key in _PROGRAMME_FIRST_ROUTES:  # 28cb7d955: a preview finds the programme before it reads the command
        from apps.events.hackathons.admission_models import HackathonConfig
        HackathonConfig.objects.create(event=w["event"], enabled=True, attendance_required=False)
    missing = {k: (MISSING if isinstance(v, int) else v) for k, v in ids.items()}
    missing["makerspace_slug"] = "no-such-space"
    foreign = _client(w["foreign"])
    real, absent = _call(foreign, key, ids), _call(foreign, key, missing)
    observed = {"foreign": real, "missing": absent, "own": _call(_client(own), key, ids)}
    _pinned(key, observed)
    for label, answer in observed.items():
        _check(label, key, answer, refusal=False)
    if not DISCOVER:
        name = f"tenancy|{key[0]}|{key[1]}"
        if name in KNOWN:
            assert real != absent, f"{name} now answers identically; remove it from sweep_events_known.json"
        else:
            assert real == absent, f"{key}: foreign id {real} differs from missing id {absent} (existence oracle)"
