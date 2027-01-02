"""One source-derived callable dispatcher, used by proofs AND missing cases.

HTTP syntax uses d04_requests' bridge to the shared request factory. A callable
also needs an independent effect oracle and a domain fixture; neither can be
inferred from a serializer. Unsupported constructions remain explicit failures.
"""
import ast
from functools import lru_cache
from importlib import import_module
import inspect

from tests.census.adapters.serializer_factory_D06 import UnsupportedAdapter
from tests.census.inventory_census_D04 import BACKEND


@lru_cache(maxsize=None)
def source_tree(path):
    return ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))


@lru_cache(maxsize=None)
def declaration(operation):
    if operation.startswith("beat::"):
        raise UnsupportedAdapter(f"{operation}: scheduled worker needs a persisted sweep/effect oracle")
    path, name = operation.split("::")
    node = source_tree(path)
    for owner in name.split("."):
        matches = [child for child in node.body if isinstance(
            child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child.name == owner]
        if len(matches) != 1:
            raise UnsupportedAdapter(f"{operation}: lexical owner is not directly constructible")
        node = matches[0]
    return node


def function_for(operation):
    """Bind the live function, never compile or execute an extracted AST body."""
    declaration(operation)
    path, name = operation.split("::")
    value = import_module(path.removesuffix(".py").replace("/", "."))
    for owner in name.split("."):
        if not hasattr(value, owner):
            raise UnsupportedAdapter(f"{operation}: closure requires its owning command and lock world")
        value = getattr(value, owner)
    return value


def callable_case(operation, exercise):
    """Derive invocation from the real signature; fixtures/oracles stay reviewed."""
    def run(scenario, patch):
        function = function_for(operation)

        def invoke(*args, **values):
            inspect.signature(function).bind(*args, **values)
            return function(*args, **values)

        exercise(invoke, scenario, patch)
    return run


def build(operation, cases):
    """Every D04 behavioral parameter, including proof gaps, reaches here."""
    if operation in cases:
        return cases[operation]
    # A registered worker/closure exercises its public owning command. Requiring
    # a directly importable lexical body first made such adapters unreachable.
    node = declaration(operation)
    name = operation.split("::")[1]
    arguments = [arg.arg for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs)]
    if any(isinstance(child, ast.FunctionDef) for child in ast.walk(node) if child is not node) or "." in name:
        prerequisite = "owning command/class fixture, lock world and independent persisted-effect oracle"
    else:
        prerequisite = "reviewed argument witnesses and independent boundary/effect oracle"
    raise UnsupportedAdapter(f"{operation}({', '.join(arguments)}): {prerequisite}")
