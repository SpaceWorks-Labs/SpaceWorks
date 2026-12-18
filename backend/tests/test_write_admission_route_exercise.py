"""Cite existing HTTP tests for resolver methods without a dedicated admission race."""

import ast
import json
from collections import defaultdict
from functools import lru_cache
from importlib import import_module
from pathlib import Path

import pytest

from tests.census.inventory_census_D07 import Operation
from tests.flows.cite_core import _method_hit, relation
from tests.flows.cite_facts import Fact
from tests.flows.cite_scan import _index, scan
from tests.flows.guard_core import load_registry
from tests.flows.node_ids import node_exists
from tests.flows.route_enum import normalise

pytestmark = [pytest.mark.area_tenancy, pytest.mark.area_tenant_migration]

# Exact HTTP exercises added after the route matrices were indexed.
_HTTP_EXERCISES = {
    ("member-project-pending-invite", "DELETE"):
        "tests/fork_parity/test_lim_h1_showcase.py::test_owner_lists_and_cancels_pending_teammate_invitation",
    ("public-hosting-request-resend-confirmation", "POST"):
        "tests/fork_parity/test_lim_h1_hosting.py::test_an_invited_applicant_can_recover_confirmation_after_the_invitation_expires",
}
_INACTIVE_MARKS = {"skip", "skipif", "migration", "allow_unadmitted_write"}


def _active_marks(marks):
    if hasattr(marks, "name"):
        marks = (marks,)
    return not any(getattr(mark, "name", None) in _INACTIVE_MARKS for mark in marks)


@lru_cache(maxsize=None)
def _tracked_node(node):
    if not node_exists(node):
        return False
    filename, *names = node.split("[", 1)[0].split("::")
    index = _index(filename)
    expressions = [index["assigns"].get("pytestmark")]
    if len(names) == 2:
        cls = index["classes"][names[0]]
        expressions.extend(cls.decorator_list)
        for member in cls.body:
            if isinstance(member, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "pytestmark"
                                                      for target in member.targets):
                expressions.append(member.value)
        function = next(member for member in cls.body if getattr(member, "name", None) == names[1])
    else:
        function = index["funcs"][names[0]]
    expressions.extend(function.decorator_list)
    return not any(isinstance(part, ast.Attribute) and part.attr in _INACTIVE_MARKS
                   for expression in expressions if expression is not None for part in ast.walk(expression))


# Prefer edit-flow success/refusal evidence. D07 can also show a route was
# dispatched, even where the request is refused before it changes any rows.
@lru_cache(maxsize=1)
def _matrix_exercises():
    registry, _, _ = load_registry()
    result = defaultdict(list)
    for key, entry in registry.items():
        for nodes in (*entry["states"].values(), entry["seen"], entry["roles"], entry["tenancy"]):
            if isinstance(nodes, list):
                result[key].extend(nodes)
    return result


@lru_cache(maxsize=1)
def _d07_exercises():
    """Join exact mounted operations from existing parameter sets, including D07 pins."""
    result = defaultdict(list)
    census = Path(__file__).parent / "census"
    for path in sorted(census.glob("test_*_D07.py")):
        if not path.stem.startswith(("test_inv_", "test_role_matrix", "test_tenancy", "test_related",
                                     "test_objects", "test_generated_objects", "test_org_", "test_non_role",
                                     "test_protocols", "test_kinds_")):
            continue
        module = import_module(f"tests.census.{path.stem}")
        if not _active_marks(getattr(module, "pytestmark", ())):
            continue
        for name, fn in vars(module).items():
            if not name.startswith("test_") or getattr(fn, "__module__", None) != module.__name__:
                continue
            for mark in getattr(fn, "pytestmark", ()):
                if mark.name != "parametrize":
                    continue
                for case in mark.args[1]:
                    values = getattr(case, "values", case if isinstance(case, tuple) else (case,))
                    marks = (*getattr(case, "marks", ()), *getattr(fn, "pytestmark", ()))
                    if not _active_marks(marks):
                        continue
                    case_id = getattr(case, "id", None)
                    op = next((value for value in values if isinstance(value, Operation)), None)
                    if op is not None:
                        identity = (op.name, op.method, normalise(op.path))
                    elif case_id and case_id.count("@@") >= 2:
                        route, method, path_template, *_ = case_id.split("@@")
                        identity = (route, method, normalise(path_template))
                    else:
                        continue
                    node = f"tests/census/{path.name}::{name}"
                    result[identity].append(f"{node}[{case_id}]" if case_id else node)
    return result


@lru_cache(maxsize=None)
def _route_exercise(key, name, path):
    # A name-only citation cannot distinguish two mounts using the same name.
    unique_name = name if not key[0].startswith("path:") else None
    fact = Fact("http", name=(unique_name or "").rpartition(":")[2], full_name=unique_name, route=path)
    for node in dict.fromkeys(_matrix_exercises().get(key, ())):
        if (_tracked_node(node) and relation(key, fact, node, set()) in {"name", "path", "pins"}
                and _method_hit(key[1], scan(node))):
            return node
    candidates = _d07_exercises().get((name, key[1], path), ())
    return next((node for node in candidates if _tracked_node(node)), _HTTP_EXERCISES.get(key))


def route_exercises(routes):
    return {key: node for key, facts in routes.items()
            if (node := _route_exercise(key, facts["name"], facts["route"])) and _tracked_node(node)}


def test_remaining_route_methods_have_tracker_exercises(record_property):
    from tests.write_admission_census import known
    from tests.write_admission_census.catalog import api_mutations, generated_cases
    from tests.write_admission_census.exclusions import EXCLUSIONS

    routes = {key: route for key, route in api_mutations().items()
              if key not in known.CASES and key not in generated_cases() and key not in EXCLUSIONS}
    assert _HTTP_EXERCISES.keys() <= api_mutations().keys()
    exercised = route_exercises(routes)
    record_property("write_admission_tracker_exercises", json.dumps(
        [{"route": routes[key]["route"], "method": key[1], "test": node}
         for key, node in sorted(exercised.items())]))
    assert all(node_exists(node) for node in exercised.values())
    missing = sorted(routes.keys() - exercised.keys())
    assert not missing, "\n".join(f"{method} {routes[key, method]['route']} ({key})" for key, method in missing)
