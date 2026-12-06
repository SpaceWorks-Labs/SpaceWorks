"""Static check that a cited pytest node id names a real test (decision 1123).

``tests/x/test_y.py::TestClass::test_name[param]`` -> the file exists and the (class, function)
pair is defined in it. Parametrize ids are ignored; collection would be slower and import-heavy.
"""
from __future__ import annotations

import ast
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]


@lru_cache(maxsize=None)
def _defs(rel_path: str) -> frozenset:
    path = BACKEND / rel_path
    if not path.is_file():
        return frozenset()
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    found = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.add((None, node.name))
        elif isinstance(node, ast.ClassDef):
            found.add((node.name, None))
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found.add((node.name, item.name))
    return frozenset(found)


def node_exists(node_id: str) -> bool:
    node_id = node_id.split("[", 1)[0]
    file_part, *rest = node_id.split("::")
    defs = _defs(file_part)
    if not defs:
        return False
    if len(rest) == 1:
        return (None, rest[0]) in defs
    if len(rest) == 2:
        return (rest[0], rest[1]) in defs
    return False
