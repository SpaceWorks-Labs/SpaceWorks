"""Edit-flow coverage guard (decision 1123): "full edit-flow tests" made machine-checkable.

Every state-changing surface -- HTTP write route, /control/ admin action, writing management command --
must be registered in a ``matrix_<module>.py`` ``EDIT_FLOW_MATRIX`` with the object states it is
tested in, its role-family and foreign-id tests, or a reviewed N/A reason. Adding a route without
registering it fails ``test_every_surface_is_registered``. Open gaps are reported per module on every
run and are a release blocker under ``FLOW_GUARD_RELEASE=1`` (see ``test_release_gate``).
"""
from __future__ import annotations

import os

import pytest

from tests.flows import guard_core, route_enum
from tests.flows.excluded import EXCLUDED, EXCLUDED_NAME_PATTERNS, EXCLUDED_PREFIXES
from tests.flows.states import known_objects, object_states


def _surfaces():
    out = {k: {"module": route_enum.module_of(i["module"]), "route": i["route"], "name": i["name"]} for k, i in route_enum.http_routes().items()}
    out.update({k: {"module": i["module"], "route": None} for k, i in route_enum.control_actions().items()})
    out.update({k: {"module": i["module"], "route": None} for k, i in route_enum.commands().items()})
    return out


def _fmt(keys):
    return "\n".join(f"  {k[0]} {k[1]}" for k in keys)


@pytest.fixture(scope="module")
def registry():
    return guard_core.load_registry()


def test_registry_has_no_duplicate_keys(registry):
    assert not registry[2], (
        "each route belongs to exactly ONE matrix file (the app that owns the view); merge the evidence into one:\n"
        + "\n".join(f"  {k[0]} {k[1]}: {a}.py AND {b}.py" for k, a, b in registry[2])
    )


def test_every_surface_is_registered(registry):
    missing = guard_core.unregistered(_surfaces(), registry[0], EXCLUDED, EXCLUDED_PREFIXES)
    assert not missing, (
        f"{len(missing)} state-changing surface(s) have no EDIT_FLOW_MATRIX entry (add one to "
        f"matrix_<module>.py, or to excluded.py with a reason):\n{_fmt(missing)}"
    )


def test_no_registry_entry_for_a_vanished_surface(registry):
    gone = guard_core.stale(_surfaces(), registry[0])
    assert not gone, f"registered but no longer a state-changing surface:\n{_fmt(gone)}"


def test_excluded_entries_carry_reasons_and_are_not_also_registered(registry):
    reasons = list(EXCLUDED.values()) + list(EXCLUDED_PREFIXES.values()) + [w for _p, w in EXCLUDED_NAME_PATTERNS]
    assert all(len(r.strip()) >= guard_core.MIN_REASON for r in reasons)
    assert not set(EXCLUDED) & set(registry[0])


def test_entries_are_well_formed(registry):
    bad = guard_core.malformed(registry[0], object_states, known_objects())
    assert not bad, "\n".join(f"  {k}: {why}" for k, why in bad)


def test_every_cited_node_id_exists(registry):
    bad = guard_core.missing_nodes(registry[0])
    assert not bad, "cited tests that do not exist:\n" + "\n".join(f"  {k}: {n}" for k, n in bad)


def test_gap_report_per_module(registry, capsys):
    table = guard_core.gaps(registry[0], registry[1], object_states)
    with capsys.disabled():
        print("\nEDIT-FLOW GAPS (open = routes with any uncovered state, roles or tenancy case)\n"
              + guard_core.format_gaps(table))
    assert table


def test_release_gate_has_no_open_gap(registry):
    if os.environ.get("FLOW_GUARD_RELEASE") != "1":
        pytest.skip("report-only; the release gate runs with FLOW_GUARD_RELEASE=1")
    table = guard_core.gaps(registry[0], registry[1], object_states)
    open_total = sum(r["routes"] for r in table.values())
    assert open_total == 0, guard_core.format_gaps(table)


def test_release_gate_has_no_suspect_citation(registry):
    """Decision 1195: a cited test must reference its route; the release needs zero non-allowlisted suspects."""
    if os.environ.get("FLOW_GUARD_RELEASE") != "1":
        pytest.skip("report-only; the release gate runs with FLOW_GUARD_RELEASE=1")
    from tests.flows import cite_core, cite_facts

    found = cite_core.suspects(registry[0], registry[1], cite_facts.surface_facts(), cite_core.load_allowlist())
    assert not found, "cited tests that never reference their route:\n" + cite_core.format_counts(cite_core.counts(found))


def test_guard_catches_a_new_unregistered_route(registry):
    """Drift: a route that appears without an entry is reported, an excluded one is not."""
    # Every registered surface is present, so the new one is the ONLY unregistered key (independent of seeding progress).
    surfaces = {k: {"module": "x", "route": None, "name": None} for k in registry[0]}
    surfaces[("brand-new-route", "POST")] = {"module": "inventory", "route": "/api/v1/new/", "name": "brand-new-route"}
    assert guard_core.unregistered(surfaces, registry[0], EXCLUDED, EXCLUDED_PREFIXES) == [("brand-new-route", "POST")]
    webhook = {("some-webhook", "POST"): {"module": "payments", "route": "/api/v1/webhooks/x"}}
    assert guard_core.unregistered(webhook, {}, EXCLUDED, EXCLUDED_PREFIXES) == []


def test_guard_catches_a_vanished_route_and_a_dead_node_id():
    from tests.flows.matrix_kit import E

    reg = {("gone-route", "PATCH"): E("InventoryAsset", states={"lost": ["tests/flows/test_nope.py::test_x"]})}
    assert guard_core.stale({}, reg) == [("gone-route", "PATCH")]
    assert guard_core.missing_nodes(reg) == [(("gone-route", "PATCH"), "tests/flows/test_nope.py::test_x")]
