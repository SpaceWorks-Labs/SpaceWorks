"""Writes proven by ordinary tests, registered beside D11's own families (27 Dec).

Each `route_cases_*_census_D11.py` module holds `CASES`: `(route name, method)` to the tests that prove it,
as `"tests/...py::test_name"`. A route belongs here only when those tests send the real request and show the
success, its effect and audit row, and the refusals its view's rules call for. A test that is renamed or
removed fails this register.
"""
import ast
from functools import lru_cache
from importlib import import_module
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=None)
def _tests_in(path):
    tree = ast.parse((BACKEND / path).read_text(encoding="utf-8"))
    return {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith("test_")}


def registered():
    cases = {}
    for module in sorted(Path(__file__).parent.glob("route_cases_*_census_D11.py")):
        for key, proofs in import_module(f"tests.census.{module.stem}").CASES.items():
            assert key not in cases, ("Duplicate case ownership", key)
            assert proofs, (key, "names no test")
            for proof in proofs:
                path, name = proof.split("::")
                assert name in _tests_in(path), (key, proof, "no such test")
            cases[key] = proofs
    return cases
