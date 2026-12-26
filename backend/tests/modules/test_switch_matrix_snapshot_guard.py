"""SWITCH-MATRIX: the committed route snapshot is complete and healthy (fast, no crawl).

Every API route (method + template) of the live URL conf must be in the snapshot, so a new route cannot slip past the
per-switch cases: if this fails, run `regen_switch_matrix.py` (see that file) and commit the new snapshot.
"""

import pytest

from tests.modules.switch_matrix_helpers import (
    LIVE_FEATURES, MODULE_KEYS, MULTI_GATED, OPTIONAL, TYPED_503, api_routes, route_map,
)

NO_ROUTE_MODULES = {
    "telegram": "outbound channel; the legacy callback acknowledges and discards",
    "email": "outbound delivery policy, proven by the dispatch tests",
    "mobile": "device sessions; routes answer by credential, not tenant switch",
    "webhook": "outbound channel only; provider callbacks must keep settling already-sent work",
}
OBJECT_MODULE_PROOFS = {
    "asset_units": ("inventory/test_asset_units_switch_cx2.py", "test_asset_routes_refuse_off_restore_on_and_retain_rows"),
    "payments": ("payments/test_rail_switch_cx2.py", "test_web_and_native_rail_off_refuse_without_touching_the_debt"),
    "event_reimbursements": ("event_reimbursements/test_module_switch_cx2.py", "test_reimbursement_routes_refuse_off_and_restore_retained_programme"),
}


def test_every_api_route_is_in_the_snapshot():
    live = {(m, t) for t, methods in api_routes() for m in methods if m in {"GET", "POST"}}
    known = set(route_map()["base"])
    new = sorted(live - known)
    assert not new, f"routes missing from switch_matrix_snapshot.json (run regen_switch_matrix.py): {new[:10]}"


@pytest.mark.parametrize("state", ["base", "cold", "nofeat"])
def test_no_route_answers_5xx_in_any_switch_state(state):
    broken = sorted(f"{m} {t} -> {v}" for (m, t), v in route_map()[state].items()
                    if v[0] >= 500 and not (v[0] == 503 and t in TYPED_503))
    assert not broken, "\n" + "\n".join(broken)
    for (_m, t), v in route_map()[state].items():
        if t in TYPED_503 and v[0] == 503:
            assert v[1] in {None, "recovery_unavailable"} or (
                t == "/api/v1/health/readiness/" and v[1] == "readiness_unavailable"), (t, v)


def test_every_route_no_single_module_refuses_is_a_declared_either_or_route():
    undeclared = sorted(set(route_map()["either"]) - set(MULTI_GATED))
    assert not undeclared, f"routes refused with core only but by no single module: {undeclared}"


def test_every_optional_module_gates_a_route_or_is_declared_routeless():
    state = route_map()
    owned = ({k for group in state["gates"].values() for k in group}
             | {k for g in MULTI_GATED.values() for k in g} | set(OBJECT_MODULE_PROOFS))
    import ast
    from pathlib import Path
    for path, test in OBJECT_MODULE_PROOFS.values():
        tree = ast.parse((Path(__file__).parents[1] / path).read_text(encoding="utf-8"))
        assert any(isinstance(node, ast.FunctionDef) and node.name == test for node in tree.body), (path, test)
    missing = set(OPTIONAL) - owned - set(NO_ROUTE_MODULES)
    assert not missing, f"no route found for {sorted(missing)}: add a probe or declare it routeless with a reason"
    assert not (set(NO_ROUTE_MODULES) & owned), sorted(set(NO_ROUTE_MODULES) & owned)
    assert owned <= set(MODULE_KEYS), owned - set(MODULE_KEYS)


def test_every_capability_that_gates_a_route_is_a_live_registered_capability():
    keys = set(route_map()["features"].values())
    assert keys <= set(LIVE_FEATURES), keys - set(LIVE_FEATURES)
    assert len(keys) > 20


# --- the snapshot may only encode DECIDED behaviour ----------------------------------------------------------------
# Decisions 218/254: a switch that is off removes the surface (404, `module_disabled` for a shared guard, or the
# dedicated surface's own 404), and one that is on serves it normally. These rules are written here, from the registry,
# NOT read back from the crawl, so `regen_switch_matrix.py` cannot rewrite an expected refusal into a success: a
# regenerated snapshot that contradicts them fails this file and cannot be committed green.

REFUSAL_CODES = {None, "module_disabled", "shop_closed", "capability_disabled"}


def test_every_gated_route_is_refused_with_a_404_when_its_module_is_off():
    from tests.modules.switch_matrix_not_found_gates import NOT_FOUND_GATED
    from tests.modules.switch_matrix_owner_first import OWNER_FIRST
    owner_first = {tuple(key.split(" ", 1)): concealed for key, (_m, concealed, _d) in OWNER_FIRST.items()}
    state, wrong = route_map(), []
    for route, group in state["gates"].items():
        status, code = state["cold"][route][:2]
        if route in owner_first:
            # Owner decision 677: a non-owner gets the reviewed concealed answer whatever the switch (520/525/534).
            if tuple(state["cold"][route]) != owner_first[route] or route in state["typed"]:
                wrong.append((route, "owner-first route must conceal", state["cold"][route]))
        elif status != 404 or (code not in REFUSAL_CODES and not (
                code == "not_found" and " ".join(route) in NOT_FOUND_GATED)):  # decision 984b: reviewed bare-404 gates only
            wrong.append((route, status, code))
        if route in state["typed"] and code != "module_disabled":
            wrong.append((route, "typed gate must answer module_disabled", code))
    assert not wrong, f"snapshot contradicts the off rule (404 refusal): {wrong[:10]}"


def test_a_typed_gate_names_a_real_optional_module_never_a_core_one():
    from tests.modules.switch_matrix_helpers import CORE
    state = route_map()
    for route, group in state["gates"].items():
        assert group <= set(OPTIONAL), (route, sorted(group - set(OPTIONAL)))
        assert not (group & CORE), (route, "a core module cannot be switched off, so it cannot gate")


def test_every_gated_route_is_served_normally_when_everything_is_on():
    state, wrong = route_map(), []
    for route in list(state["gates"]) + list(MULTI_GATED):
        status, code = state["base"][route][:2]
        if status >= 500 or code in {"module_disabled", "feature_disabled"}:
            wrong.append((route, status, code))
    assert not wrong, f"snapshot contradicts the on rule (served): {wrong[:10]}"


def test_every_either_or_route_is_declared_by_hand_with_registered_modules():
    for route, group in MULTI_GATED.items():
        assert group <= set(OPTIONAL), (route, group)
        assert len(group) >= 2, route


def test_a_capability_refusal_is_a_404_feature_disabled_and_served_when_the_capability_is_on():
    state = route_map()
    for route, key in state["features"].items():
        assert state["nofeat"][route][:2] == (404, "feature_disabled"), (route, state["nofeat"][route])
        assert state["base"][route][1] != "feature_disabled", (route, key)


def test_mutating_verbs_on_known_surfaces_are_covered_without_another_url_crawl():
    from tests.modules.switch_matrix_helpers import MULTI_FEATURE_GATED, variant_cases
    state = route_map()
    shared = {template for _, template in (*MULTI_GATED, *MULTI_FEATURE_GATED)}
    covered = set(state["base"]) | {case[2] for case in variant_cases()}
    templates = {template for _, template in (*state["gates"], *state["features"])} - shared
    for template, methods in api_routes():
        if template in templates:
            assert {(method, template) for method in methods} <= covered, template
    assert len(variant_cases()) <= 8 * 150, "add another method shard before expanding past 150 cases per file"


def _object_keys(catalogue, operation):
    """Use the catalogue's full contract; key order does not imply key kind (#520)."""
    if hasattr(catalogue, "keys_for"):
        keys = tuple(catalogue.keys_for(operation))
    else:
        keys = (catalogue.MODULES[operation.target],
                *((operation.feature,) if operation.feature else ()))
    # Parentless features and additional optional modules are both removable.
    # Core, retired and unregistered keys must never become switch cases.
    if not keys or not set(keys) <= set(OPTIONAL) | set(LIVE_FEATURES):
        raise AssertionError((catalogue.__name__, keys))
    if operation.feature is not None and operation.feature not in LIVE_FEATURES:
        raise AssertionError((catalogue.__name__, operation))
    return keys


def test_seeded_object_operations_are_live_unique_and_every_case_has_exactly_one_shard():
    import ast
    from importlib import import_module
    from pathlib import Path
    from django.urls import resolve, reverse
    from tests.modules.switch_matrix_helpers import _methods

    directory, seen = Path(__file__).parent, set()
    paths = sorted(directory.glob("switch_matrix_object_contracts*.py"))
    assert paths, "seeded object catalogues disappeared"
    for path in paths:
        catalogue = import_module(f"tests.modules.{path.stem}")
        operations = catalogue.OPERATIONS
        assert set(catalogue.MODULES.values()) <= set(MODULE_KEYS), path.name
        expected = {(index, key, native) for index, op in enumerate(operations)
                    for key in _object_keys(catalogue, op) for native in (False, True)}
        mounted = []
        for test in directory.glob("test_switch_matrix_objects_*.py"):
            tree = ast.parse(test.read_text(encoding="utf-8-sig"))
            imports = {alias.asname or alias.name for node in tree.body
                       if isinstance(node, ast.ImportFrom) and node.module == catalogue.__name__
                       for alias in node.names if alias.name == "object_cases"}
            mounted.extend(node.args[0].value for node in ast.walk(tree)
                           if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                           and node.func.id in imports and node.args
                           and isinstance(node.args[0], ast.Constant))
        shards = getattr(catalogue, "SHARDS", len(mounted))
        assert shards > 0 and sorted(mounted) == list(range(shards)), (path.name, mounted)
        cases = [case for shard in range(shards) for case in catalogue.object_cases(shard)]
        assert len(cases) == len(set(cases)) == len(expected), path.name
        assert set(cases) == expected, path.name
        for shard in range(shards):
            assert 0 < len(catalogue.object_cases(shard)) <= 150, (path.name, shard)
        for operation in operations:
            keys = _object_keys(catalogue, operation)
            # Polymorphic routes may resolve inventory or machine-owned rows
            # with distinct gates; retain both reviewed object contracts.
            identity = (operation.name, operation.method, operation.target,
                        getattr(operation, "seed", "base"), tuple(keys))
            assert identity not in seen, (path.name, identity)
            seen.add(identity)
            assert operation.status < 500 and operation.code not in {"module_disabled", "feature_disabled"}
            kwargs = {"pk": 1}
            if operation.name.endswith("signatory-detail"):
                kwargs["slot"] = 1
            if hasattr(catalogue, "route_kwargs"):
                kwargs = catalogue.route_kwargs(operation)
            match = resolve(reverse(operation.name, kwargs=kwargs))
            assert operation.method in _methods(match.func), (path.name, operation)


@pytest.mark.parametrize("name, keys", [
    ("procurement:procurement-vendor-detail", ("inventory.vendors",)),
    ("procurement:to-buy-detail", ("inventory.tobuy", "machines.tobuy", "machines")),
    ("machine-type-intake", ("machines", "machine_service", "machines.structured_intake")),
    ("admin-event-reimbursement-crew-pool", ("event_reimbursements", "events", "events.crew_claims")),
])
def test_object_key_guard_accepts_parentless_features_and_multiple_modules_in_any_order(name, keys):
    from dataclasses import replace
    from tests.modules import switch_matrix_object_contracts_rest as catalogue

    operation = next(op for op in catalogue.OPERATIONS if op.name == name)
    assert _object_keys(catalogue, operation) == keys
    reversed_keys = tuple(reversed(keys))
    assert _object_keys(catalogue, replace(operation, keys=reversed_keys)) == reversed_keys


@pytest.mark.parametrize("key", [
    "unknown_switch_matrix_module", "events.unknown_switch_matrix_feature",
    "printing", "machines.certifications", "staff_admin",
])
@pytest.mark.parametrize("first", [False, True])
def test_object_key_guard_refuses_unknown_retired_and_core_keys_in_every_position(key, first):
    from tests.modules import switch_matrix_object_contracts_rest as catalogue

    keys = (key, "events") if first else ("events", key)
    operation = catalogue.Operation("vendor", "unused", keys=keys)
    with pytest.raises(AssertionError) as refused:
        _object_keys(catalogue, operation)
    assert refused.value.args == ((catalogue.__name__, keys),)


@pytest.mark.parametrize("registry, key", [
    ("OPTIONAL", "events"), ("LIVE_FEATURES", "inventory.vendors"),
])
@pytest.mark.parametrize("first", [False, True])
def test_object_key_guard_refuses_a_previously_valid_key_missing_from_the_registry(monkeypatch, registry, key, first):
    from tests.modules import switch_matrix_object_contracts_rest as catalogue

    assert key in globals()[registry]
    monkeypatch.setitem(globals(), registry, tuple(item for item in globals()[registry] if item != key))
    keys = (key, "bookings") if first else ("bookings", key)
    operation = catalogue.Operation("vendor", "unused", keys=keys)
    with pytest.raises(AssertionError) as refused:
        _object_keys(catalogue, operation)
    assert refused.value.args == ((catalogue.__name__, keys),)


def test_object_key_guard_refuses_an_empty_contract():
    from types import SimpleNamespace
    from tests.modules.switch_matrix_object_contracts import Operation

    catalogue = SimpleNamespace(__name__="empty_contract", keys_for=lambda operation: ())
    with pytest.raises(AssertionError) as refused:
        _object_keys(catalogue, Operation("event", "unused"))
    assert refused.value.args == ((catalogue.__name__, ()),)


@pytest.mark.parametrize("feature", ["events.unknown_switch_matrix_feature", "machines.certifications"])
def test_object_key_guard_refuses_an_invalid_declared_feature_even_if_keys_for_omits_it(feature):
    from tests.modules import switch_matrix_object_contracts_rest as catalogue

    operation = catalogue.Operation("vendor", "unused", feature=feature, keys=("events",))
    with pytest.raises(AssertionError) as refused:
        _object_keys(catalogue, operation)
    assert refused.value.args == ((catalogue.__name__, operation),)


def test_signatory_detail_snapshot_pins_the_decision_507_delete_only_contract():
    template = "/api/v1/admin/events/<int:pk>/certificates/signatories/<int:slot>/"
    for state in ("base", "cold", "nofeat"):
        for method in ("GET", "POST", "PATCH", "PUT"):
            assert route_map()[state][method, template] == (405, "method_not_allowed", None)
        assert route_map()[state]["DELETE", template] == (404, "not_found", None)
