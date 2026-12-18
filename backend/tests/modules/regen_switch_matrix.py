"""Rebuild `switch_matrix_snapshot.json` (run only when the route table or module registry changed).

Not collected by default (the name is not `test_*`); run it by path through the shared lock:

    bash testlock.sh sw-regen backend/tests/modules/regen_switch_matrix.py

It takes ~10 minutes and FAILS on purpose, printing the JSON between BEGIN/END markers in the log (the isolated runner
copies the repo, so a written file would not reach the worktree). Extract with
`python backend/tests/modules/extract_switch_snapshot.py <log>`; then run `test_switch_matrix_snapshot_guard`.
"""

import json

import pytest

from tests.modules.switch_matrix_helpers import compute_route_map, encode_map
from tests.modules.switch_matrix_owner_first import OWNER_FIRST
from tests.modules.test_switch_matrix_contract import SNAPSHOT_PATH, validate_snapshot

pytestmark = [pytest.mark.django_db, pytest.mark.timeout(3000)]


_MUTATING = ("PUT ", "PATCH ", "DELETE ")


def _snapshot_scope(candidate, expected):
    """The snapshot's reviewed scope is GET/POST plus the mutating probes it already holds.

    `crawl` was widened to PUT/PATCH/DELETE (CX2, decision 507) without regenerating the snapshot, so a raw crawl now
    reports ~80 mutating routes nobody has reviewed in `REVIEWED_ON`. Widening the scope is a review decision; until it is
    taken the regenerated snapshot keeps exactly the mutating entries the committed one has.
    """
    keep = {route for route in expected["base"] if route.startswith(_MUTATING)}

    def in_scope(route):
        return not route.startswith(_MUTATING) or route in keep

    out = {}
    for name, value in candidate.items():
        if isinstance(value, dict):
            out[name] = {route: item for route, item in value.items() if in_scope(route)}
        elif isinstance(value, list):
            out[name] = [route for route in value if in_scope(route)]
        else:
            out[name] = value
    return out


def test_regenerate_snapshot():
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    candidate = _snapshot_scope(encode_map(compute_route_map()), expected)
    candidate["contracts"] = expected["contracts"]
    # Owner decision 677: the non-owner crawl cannot see an owner-first route's module gate, so the reviewed gate is
    # carried forward from the registry-backed snapshot; validate_snapshot still requires the concealed answer.
    for route in OWNER_FIRST:
        candidate["gates"][route] = expected["gates"][route]
        candidate["candidates"] = sorted(set(candidate["candidates"]) | {route})
    try:
        validate_snapshot(candidate, expected)
    except ValueError as exc:
        # `validate_snapshot` shows only the first 20 problems; list EVERY gated route that has no frozen on-response row,
        # with the response the crawl saw, so each can be reviewed and added to `test_switch_matrix_on_responses`.
        from tests.modules.test_switch_matrix_contract import reviewed_routes
        from tests.modules.test_switch_matrix_on_responses import REVIEWED_ON
        missing = {route: candidate["base"].get(route) for route in sorted(reviewed_routes(candidate)) if route not in REVIEWED_ON}
        lines = "\n".join(f"{route} | {value}" for route, value in missing.items())
        pytest.fail(f"\nUNREVIEWED-BEGIN\n{lines}\nUNREVIEWED-END\n{str(exc)[:1500]}", pytrace=False)
    text = json.dumps(candidate, sort_keys=True, indent=0)
    chunks = [text[i:i + 200] for i in range(0, len(text), 200)]
    pytest.fail("\nSNAPSHOT-BEGIN\n" + "\n".join(chunks) + "\nSNAPSHOT-END\n", pytrace=False)
