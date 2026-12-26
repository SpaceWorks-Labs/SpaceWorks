"""Writes proven by hand-written tests (success and refusal), for routes no generated family covers.

Every helper keeps its own `named_proofs_rows_<lane>_census_D11.py`, so nobody edits another's file. A row is
    (route name, method): (("tests/x.py::test_success",), ("tests/x.py::test_refused",))
Each named test must exist as a function in that file; a row for a route that is gone fails the coverage test.
"""
import ast
from functools import lru_cache
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).parent


@lru_cache(maxsize=1)
def proofs():
    rows = {}
    for path in sorted(HERE.glob("named_proofs_rows_*_census_D11.py")):
        own = import_module(f"tests.census.{path.stem}").PROOFS
        assert not rows.keys() & own.keys(), f"{path.name} repeats another file's row"
        rows.update(own)
    return rows


@lru_cache(maxsize=None)
def _functions(file):
    tree = ast.parse((HERE.parents[1] / file).read_text(encoding="utf-8"))
    return frozenset(node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef))


def named_keys():
    """(route name, method) of every row, after checking that both named sides are real, different tests."""
    for key, (success, refusal) in proofs().items():
        assert success and refusal and not set(success) & set(refusal), f"{key} needs a success and a refusal test"
        for node in (*success, *refusal):
            file, _, name = node.partition("::")
            assert name.partition("[")[0] in _functions(file), f"{key}: {node} does not exist"
    return frozenset(proofs())
