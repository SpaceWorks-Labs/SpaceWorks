"""Bidirectional joins: reviewed methods, exact mounts and executable runners."""
import ast
import inspect
import textwrap

import pytest

from tests.census.completion_contracts_census_D11 import (
    BY_OWNER, CONTRACTS, FAMILY_GAPS, REVIEWED_MODULES, covered_mounts, identity, mounted_cases, route_identity,
)
from tests.census.input_inventory_census_D09 import operations
from tests.census.route_inventory_census_D11 import routes
from tests.census.test_factory_census_D11 import keys as legacy_factory
from tests.census.test_objects_census_D11 import EXPECTED as LEGACY_OBJECTS

pytestmark = pytest.mark.area_audit


def test_every_reviewed_controller_method_is_a_case_or_a_named_gap():
    live = [route for route in routes() if route.owner.rsplit(".", 1)[0] in REVIEWED_MODULES]
    legacy = set(legacy_factory()) | set(LEGACY_OBJECTS)
    remaining = {(route.owner, route.method) for route in live if route.key not in legacy}
    assert len(BY_OWNER) == len(CONTRACTS), "Duplicate contract overwrote another command"
    assert set(BY_OWNER).isdisjoint(FAMILY_GAPS)
    assert remaining == set(BY_OWNER) | set(FAMILY_GAPS), {
        "unclassified_methods": sorted(remaining - set(BY_OWNER) - set(FAMILY_GAPS)),
        "retired_contracts_or_gaps": sorted((set(BY_OWNER) | set(FAMILY_GAPS)) - remaining)}
    assert all(reason.strip() and "\n" not in reason for reason in FAMILY_GAPS.values())


def test_completion_mounts_join_both_resolvers_including_aliases_and_initkwargs():
    cases = mounted_cases()
    assert {(op.view_key, op.method) for op, _contract in cases} == set(BY_OWNER)
    assert len(cases) == len(covered_mounts())
    expected = {route_identity(route) for route in routes() if (route.owner, route.method) in BY_OWNER}
    assert covered_mounts() == expected
    assert {identity(op) for op in operations() if (op.view_key, op.method) in BY_OWNER} == expected


def test_all_completion_parameters_call_the_real_success_and_refusal_runner():
    from tests.census.test_completion_commands_census_D11 import parameters, test_each_mount_has_success_then_exact_silent_refusal
    expected = {(row, transport) for row in CONTRACTS for transport in ("browser", "native")}
    actual = [parameter.values for parameter in parameters()]
    assert len(actual) == len(expected)
    assert set(actual) == expected
    tree = ast.parse(textwrap.dedent(inspect.getsource(test_each_mount_has_success_then_exact_silent_refusal)))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef))
    body = ast.Module(body=function.body, type_ignores=[])
    assert sorted(node.func.id for node in ast.walk(body) if isinstance(node, ast.Call)
                  and isinstance(node.func, ast.Name)) == [
                      "enumerate", "fresh_world", "len", "len", "mounted_cases", "prove"]
    calls = [node for node in ast.walk(body) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "prove"]
    assert len(calls) == 1
    assert [ast.unparse(arg) for arg in calls[0].args] == ["operation", "contract", "selected", "transport"]
    loops = [node for node in ast.walk(body) if isinstance(node, ast.For)]
    assert len(loops) == 1 and ast.unparse(loops[0].iter) == "enumerate(mounts)"
    assert calls[0] in list(ast.walk(loops[0]))
