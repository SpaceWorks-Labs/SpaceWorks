"""A test that is also called by other test files keeps a signature those calls still fit (no database).

Pytest fills a test's parameters from fixtures, but a direct caller does not: a fixture added to a shared
test fails every caller at run time, and only in the shard that runs it.
"""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TREES = {}


def tree(path):
    if path not in TREES:
        TREES[path] = ast.parse(path.read_bytes())
    return TREES[path]


def module_path(name):
    path = ROOT / f"{name.replace('.', '/')}.py"
    return path if path.is_file() else None


def parameters(path, name):
    for node in tree(path).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return node.args
    return None


def fits(args, call):
    if any(isinstance(value, ast.Starred) for value in call.args) or any(k.arg is None for k in call.keywords):
        return True
    positional = [a.arg for a in args.posonlyargs + args.args]
    required = set(positional[:len(positional) - len(args.defaults)])
    required |= {a.arg for a, default in zip(args.kwonlyargs, args.kw_defaults) if default is None}
    named = {k.arg for k in call.keywords}
    if not args.vararg and len(call.args) > len(positional):
        return False
    if not args.kwarg and named - set(positional) - {a.arg for a in args.kwonlyargs}:
        return False
    return not required - set(positional[:len(call.args)]) - named


def broken_calls(path):
    functions, modules = {}, {}
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "tests":
            for alias in node.names:
                local = alias.asname or alias.name
                submodule = module_path(f"{node.module}.{alias.name}")
                if submodule:
                    modules[local] = submodule
                elif alias.name.startswith("test_") and module_path(node.module):
                    functions[local] = (module_path(node.module), alias.name)
    for node in ast.walk(tree(path)):
        if not isinstance(node, ast.Call):
            continue
        target, func = None, node.func
        if isinstance(func, ast.Name):
            target = functions.get(func.id)
        elif isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name) and func.attr.startswith("test_"):
            target = (modules[func.value.id], func.attr) if func.value.id in modules else None
        args = target and parameters(*target)
        if args and not fits(args, node):
            yield f"{path.relative_to(ROOT).as_posix()}:{node.lineno} calls {target[1]}"


def test_every_direct_call_of_a_shared_test_fits_its_parameters():
    assert not [line for path in sorted((ROOT / "tests").rglob("*.py")) for line in broken_calls(path)]
