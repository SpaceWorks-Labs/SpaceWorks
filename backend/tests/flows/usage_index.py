"""Static index of which tests drive which URL (route, method) -- used to seed matrices (decision 1123).

Not a proof: it follows string constants, f-strings, ``reverse("name")`` and one level of local
assignment, plus helper functions that wrap a client call. A URL must be an argument of a call
whose name carries the HTTP method, so it does not over-report; dynamic URLs are under-reported.
"""
from __future__ import annotations

import ast
from pathlib import Path

from .node_ids import BACKEND

TOKENS = {"post": "POST", "put": "PUT", "patch": "PATCH", "delete": "DELETE"}


def _callee(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _method(call: ast.Call):
    name = _callee(call)
    low = name.lower()
    if low == "generic" and call.args and isinstance(call.args[0], ast.Constant):
        return str(call.args[0].value).upper()
    for tok, meth in TOKENS.items():
        if tok in low:
            return meth
    return None


def _urls(node, env, depth=0):
    """Yield ('path', str) or ('name', str) candidates for a URL expression."""
    if depth > 3 or node is None:
        return
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        if node.value.startswith("/"):
            yield "path", node.value
    elif isinstance(node, ast.JoinedStr):
        text = "".join(p.value if isinstance(p, ast.Constant) else "\x00" for p in node.values)
        if text.startswith("/"):
            yield "path", text
    elif isinstance(node, ast.Call):
        fname = _callee(node)
        if fname == "reverse" and node.args and isinstance(node.args[0], ast.Constant):
            yield "name", str(node.args[0].value)
        elif fname == "format" and isinstance(node.func, ast.Attribute):
            yield from _urls(node.func.value, env, depth + 1)
    elif isinstance(node, ast.Name) and node.id in env:
        yield from _urls(env[node.id], env, depth + 1)
    elif isinstance(node, ast.BinOp):
        yield from _urls(node.left, env, depth + 1)


def _fn_hits(fn, module_env):
    env = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            env[n.targets[0].id] = n.value
    merged_env = {**module_env, **env}
    hits, calls = set(), set()
    for call in ast.walk(fn):
        if not isinstance(call, ast.Call):
            continue
        calls.add(_callee(call))
        meth = _method(call)
        if not meth:
            continue
        args = list(call.args[:3]) + [k.value for k in call.keywords if k.arg in ("path", "url")]
        for arg in args:
            for kind, val in _urls(arg, merged_env):
                hits.add((kind, val, meth))
    return hits, calls


def build_index(tests_dir: Path | None = None):
    """Return {node_id: {(kind, value, METHOD)}} including hits made through test helpers."""
    root = tests_dir or BACKEND / "tests"
    tests, helpers = {}, {}
    for path in sorted(root.rglob("*.py")):
        if "flows" in path.parts or "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = path.relative_to(BACKEND).as_posix()
        menv = {}
        for n in tree.body:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                menv[n.targets[0].id] = n.value
        funcs = []
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs.append((None, n))
            elif isinstance(n, ast.ClassDef):
                funcs += [(n.name, i) for i in n.body if isinstance(i, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for cls, fn in funcs:
            hits, calls = _fn_hits(fn, menv)
            if fn.name.startswith("test"):
                tests[f"{rel}::{cls + '::' if cls else ''}{fn.name}"] = (hits, calls)
            elif hits:
                helpers.setdefault(fn.name, set()).update(hits)
    out = {}
    for node, (hits, calls) in tests.items():
        merged = set(hits)
        for c in calls:
            merged |= helpers.get(c, set())
        if merged:
            out[node] = merged
    return out


def name_mentions(names, tests_dir: Path | None = None):
    """{name: [node ids]} for tests whose body mentions ``name`` as a string constant.

    Used for management commands (``call_command("x")``) and admin action names, which have no URL.
    """
    root = tests_dir or BACKEND / "tests"
    wanted = set(names)
    out: dict = {}
    for path in sorted(root.rglob("*.py")):
        if "flows" in path.parts or "__pycache__" in path.parts:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = path.relative_to(BACKEND).as_posix()
        funcs = []
        for n in tree.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs.append((None, n))
            elif isinstance(n, ast.ClassDef):
                funcs += [(n.name, i) for i in n.body if isinstance(i, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for cls, fn in funcs:
            if not fn.name.startswith("test"):
                continue
            node = f"{rel}::{cls + '::' if cls else ''}{fn.name}"
            for c in ast.walk(fn):
                if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value in wanted:
                    out.setdefault(c.value, set()).add(node)
    return {k: sorted(v) for k, v in out.items()}
