"""Static scan of one cited test (decision 1195, CITE-AUDIT): what does it reference?

``scan(node_id)`` -> ``Scan``: every string constant (f-strings rendered with a placeholder), every identifier,
every import path and the text of every JSON data file the test reaches. "Reaches" means the test function's own
AST plus fixtures, same-module helpers, class setup, referenced module constants, conftest fixtures and helpers
imported from ``tests.*`` modules (bounded depth). Pure ``ast``; no Django, no collection.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
PLACEHOLDER = "\x00"
MAX_DEPTH = 5
_SETUP = ("setUp", "setup_method", "setUpClass", "setup")


@dataclass
class Scan:
    consts: set = field(default_factory=set)
    idents: set = field(default_factory=set)
    imports: set = field(default_factory=set)
    data_text: str = ""
    found: bool = True


@lru_cache(maxsize=None)
def _index(rel_path: str):
    path = BACKEND / rel_path
    if not path.is_file():
        return None
    tree = ast.parse(path.read_text(encoding="utf-8-sig"))
    funcs, classes, assigns, imported = {}, {}, {}, {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            funcs[node.name] = node
        elif isinstance(node, ast.ClassDef):
            classes[node.name] = node
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigns[target.id] = node.value
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            assigns[node.target.id] = node.value
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                imported[alias.asname or alias.name] = (node.module or "", node.level, alias.name)
    return {"funcs": funcs, "classes": classes, "assigns": assigns, "imported": imported, "dir": (BACKEND / rel_path).parent}


def _resolve_module(rel_path: str, module: str, level: int):
    """Return the backend-relative path of a ``tests.*`` / relative module, else None."""
    if level:
        base = (BACKEND / rel_path).parent
        for _ in range(level - 1):
            base = base.parent
        target = base.joinpath(*module.split(".")) if module else base
    elif module.startswith("tests"):
        target = BACKEND.joinpath(*module.split("."))
    else:
        return None
    for cand in (target.with_suffix(".py"), target / "__init__.py"):
        if cand.is_file():
            return cand.relative_to(BACKEND).as_posix()
    return None


def _static_str(node, rel_path: str, depth: int = 0, local=None):
    """Best-effort value of a string expression: constants, module-level names, ``+`` and f-strings; unknown parts
    become PLACEHOLDER. Returns None when the expression is not string-shaped at all."""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else None
    if isinstance(node, ast.JoinedStr):
        parts = []
        for part in node.values:
            if isinstance(part, ast.Constant):
                parts.append(part.value)
            else:
                value = _static_str(part.value, rel_path, depth + 1, local)
                parts.append(PLACEHOLDER if value is None else value)
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, right = _static_str(node.left, rel_path, depth + 1, local), _static_str(node.right, rel_path, depth + 1, local)
        if left is None and right is None:
            return None
        return (PLACEHOLDER if left is None else left) + (PLACEHOLDER if right is None else right)
    if isinstance(node, ast.Name) and depth < 4:
        if local and node.id in local:  # a name bound once inside the function being scanned (RECOVER-LEND)
            return _static_str(local[node.id], rel_path, depth + 1, local)
        index = _index(rel_path)
        if not index:
            return None
        if node.id in index["assigns"]:
            return _static_str(index["assigns"][node.id], rel_path, depth + 1)
        if node.id in index["imported"]:
            module, level, original = index["imported"][node.id]
            target = _resolve_module(rel_path, module, level)
            other = _index(target) if target else None
            if other and original in other["assigns"]:
                return _static_str(other["assigns"][original], target, depth + 1)
    return None


def _conftests(rel_path: str):
    here = (BACKEND / rel_path).parent
    while BACKEND / "tests" in (here, *here.parents) and here != BACKEND.parent:
        cand = here / "conftest.py"
        if cand.is_file():
            yield cand.relative_to(BACKEND).as_posix()
        if here == BACKEND / "tests":
            break
        here = here.parent


def _local_strings(node) -> dict:
    """Names assigned exactly once in a function body (``base = f"/api/.../{pk}/x"``); a rebound name is ambiguous."""
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return {}
    bound: dict = {}
    for sub in ast.walk(node):
        if isinstance(sub, ast.Assign) and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name):
            bound.setdefault(sub.targets[0].id, []).append(sub.value)
    return {name: values[0] for name, values in bound.items() if len(values) == 1}


class _Walker:
    def __init__(self):
        self.scan = Scan()
        self.seen: set = set()
        self.json_names: set = set()
        self.local_imports: dict = {}  # (file, name) -> (module, level, original): ``from x import y`` inside a function

    def add(self, node, rel_path, cls, depth):
        index = _index(rel_path)
        local = _local_strings(node)
        for sub in ast.walk(node):  # function-local imports must resolve before the names that use them are met
            if isinstance(sub, ast.ImportFrom):
                for alias in sub.names:
                    self.local_imports[(rel_path, alias.asname or alias.name)] = (sub.module or "", sub.level, alias.name)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                self.scan.consts.add(sub.value)
                if sub.value.endswith(".json") and not rel_path.endswith("conftest.py"):  # a shared fixture's data is not the test's sweep
                    self.json_names.add((rel_path, sub.value))
            elif isinstance(sub, (ast.JoinedStr, ast.BinOp)):
                text = _static_str(sub, rel_path, 0, local)
                if text:
                    self.scan.consts.add(text)
            elif isinstance(sub, ast.Name):
                self.scan.idents.add(sub.id)
                self._follow(sub.id, rel_path, index, cls, depth)
            elif isinstance(sub, ast.Attribute):
                self.scan.idents.add(sub.attr)
                if isinstance(sub.value, ast.Name) and sub.value.id in ("self", "cls"):
                    self._follow_method(sub.attr, rel_path, cls, depth)
            elif isinstance(sub, ast.ImportFrom):
                mod = sub.module or ""
                self.scan.imports.add(mod)
                for alias in sub.names:
                    self.scan.imports.add(f"{mod}.{alias.name}")
                    self.scan.idents.add(alias.name)
            elif isinstance(sub, ast.Import):
                for alias in sub.names:
                    self.scan.imports.add(alias.name)
            elif isinstance(sub, ast.arg) and index:
                self._follow(sub.arg, rel_path, index, cls, depth, fixture=True)

    def _follow_method(self, name, rel_path, cls, depth):
        index = _index(rel_path)
        if depth >= MAX_DEPTH or not index or cls not in index["classes"]:
            return
        for item in index["classes"][cls].body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == name:
                self._visit(("m", rel_path, cls, name), item, rel_path, cls, depth + 1)
            elif isinstance(item, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in item.targets):
                self._visit(("a", rel_path, cls, name), item.value, rel_path, cls, depth + 1)

    def _follow(self, name, rel_path, index, cls, depth, fixture=False):
        if depth >= MAX_DEPTH or not index:
            return
        if name in index["funcs"]:
            self._visit(("f", rel_path, name), index["funcs"][name], rel_path, None, depth + 1)
        elif name in index["assigns"] and not fixture:
            self._visit(("v", rel_path, name), index["assigns"][name], rel_path, None, depth + 1)
        elif name in index["imported"] or (rel_path, name) in self.local_imports:
            module, level, original = index["imported"].get(name) or self.local_imports[(rel_path, name)]
            target = _resolve_module(rel_path, module, level)
            other = _index(target) if target else None
            if other and original in other["funcs"]:
                self._visit(("f", target, original), other["funcs"][original], target, None, depth + 1)
            elif other and original in other["assigns"] and not fixture:
                self._visit(("v", target, original), other["assigns"][original], target, None, depth + 1)
        elif fixture:
            for conf in _conftests(rel_path):
                other = _index(conf)
                if other and name in other["funcs"]:
                    self._visit(("f", conf, name), other["funcs"][name], conf, None, depth + 1)
                    break

    def _visit(self, key, node, rel_path, cls, depth):
        if key in self.seen:
            return
        self.seen.add(key)
        self.add(node, rel_path, cls, depth)


def _param_text(node_id: str) -> str:
    return node_id.split("[", 1)[1].rstrip("]") if "[" in node_id else ""


@lru_cache(maxsize=None)
def _json_text(rel_path: str, name: str) -> str:
    """Only the flow-guard sweep pins (``tests/flows/*.json``) count: other suites' pin files list routes for other reasons."""
    cand = Path(__file__).parent / Path(name).name
    return cand.read_text(encoding="utf-8-sig") if cand.is_file() else ""


@lru_cache(maxsize=None)
def scan(node_id: str) -> Scan:
    base = node_id.split("[", 1)[0]
    file_part, *rest = base.split("::")
    index = _index(file_part)
    walker = _Walker()
    cls, name = (rest[0], rest[1]) if len(rest) == 2 else (None, rest[-1] if rest else None)
    node = None
    if index and name:
        node = (index["classes"].get(cls) and next(
            (i for i in index["classes"][cls].body if isinstance(i, (ast.FunctionDef, ast.AsyncFunctionDef)) and i.name == name), None
        )) if cls else index["funcs"].get(name)
    if node is None:
        walker.scan.found = False
        return walker.scan
    walker.seen.add(("t", file_part, cls, name))
    walker.add(node, file_part, cls, 0)
    if cls:
        for setup in _SETUP:
            walker._follow_method(setup, file_part, cls, 0)
    param = _param_text(node_id)
    if param:
        walker.scan.consts.add(param)
    walker.scan.data_text = "\n".join(_json_text(r, n) for r, n in sorted(walker.json_names))
    return walker.scan
