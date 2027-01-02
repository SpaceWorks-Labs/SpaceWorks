"""Shared check for CX9 reconciliation tests that cite an existing proof instead of duplicating it.

A citation is ``"tests/<path>.py::<test function>"`` (optionally ``::Class::test``). ``source_of``
returns the cited function's source; ``assert_cited`` fails when the file or function is gone or
when the cited body no longer contains every required oracle string (status/code/table), so a
deleted or weakened proof turns the reconciliation red instead of silently passing.
"""
import ast
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=None)
def _functions(path):
    source = (BACKEND / path).read_text(encoding="utf-8")
    lines = source.splitlines()

    def segment(node):  # decorators included: parametrized oracles live there
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])
        return "\n".join(lines[start - 1:node.end_lineno])

    found = {}
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found[f"{node.name}::{child.name}"] = segment(child)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.setdefault(node.name, segment(node))
    return found


def source_of(citation):
    path, _, name = citation.partition("::")
    assert (BACKEND / path).is_file(), f"cited proof file is gone: {citation}"
    functions = _functions(path)
    assert name in functions, f"cited proof function is gone: {citation}"
    return functions[name]


def assert_cited(citation, *oracles):
    body = source_of(citation)
    assert name_is_test(citation), f"citation is not a test function: {citation}"
    missing = [oracle for oracle in oracles if oracle not in body]
    assert not missing, f"{citation} no longer asserts {missing}"


def name_is_test(citation):
    return citation.rsplit("::", 1)[-1].startswith("test")
