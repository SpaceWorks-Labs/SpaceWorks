"""Pure-AST derivation of thin Celery wrappers and Beat references (wave 630, round 3).

No product code is imported here, so the registry can call it at collection time. Every answer is
re-derived from the CURRENT source on every run: a wrapper that grows its own logic, forwards a
time-derived argument, or loses its single service call stops matching and drops back to a gap row.

A *thin wrapper* is a function whose body is, after the docstring, only imports plus ONE statement
``return target(args)`` or ``target(args)``, where each argument is a constant, one of the
wrapper's own parameters, a module-level UPPER_CASE constant, or ``bool/int/str`` of those. Such a
wrapper has no clock and no temporal branch of its own: its time behaviour is exactly its target's.
"""
import ast
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[3]
COERCIONS = frozenset({"bool", "int", "str"})


@dataclass(frozen=True)
class Delegation:
    wrapper: str        # operation key of the wrapper
    target: str         # operation key of the service function it calls
    patch_module: str   # module whose attribute the call resolves through at call time
    patch_attr: str     # attribute name in that module
    returns: bool       # True for ``return target(...)``
    params: tuple       # ((name, has_default), ...) of the wrapper
    args: tuple         # ast.expr nodes for positional args
    keywords: tuple     # ((name, ast.expr), ...)
    task_name: str      # shared_task name= literal, or ""


@lru_cache(maxsize=96)
def tree_of(path):
    return ast.parse((BACKEND / path).read_text(encoding="utf-8-sig"))


def module_path(module):
    """apps.x.y -> apps/x/y.py, or apps/x/y/__init__.py for a package; None if neither exists."""
    base = module.replace(".", "/")
    for candidate in (base + ".py", base + "/__init__.py"):
        if (BACKEND / candidate).is_file():
            return candidate
    return None


def package_of(path):
    parts = path.removesuffix(".py").split("/")
    return ".".join(parts if parts[-1] == "__init__" and parts.pop() else parts[:-1])


def absolute(node, path):
    if not node.level:
        return node.module or ""
    package = package_of(path).split(".")
    package = package[:len(package) - (node.level - 1)]
    return ".".join(package + ([node.module] if node.module else []))


def top_level_function(tree, name):
    found = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    return found[0] if len(found) == 1 else None


def imports_of(body, path):
    """local name -> (module, original name) for ImportFrom statements directly in ``body``."""
    result = {}
    for node in body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                result[alias.asname or alias.name] = (absolute(node, path), alias.name)
    return result


def constants_of(tree):
    return {t.id for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant)
            for t in n.targets if isinstance(t, ast.Name) and t.id.isupper()}


def plain(node, parameters, constants):
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Name):
        return node.id in parameters or node.id in constants
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in COERCIONS
            and len(node.args) == 1 and not node.keywords):
        return plain(node.args[0], parameters, constants)
    return False


def resolve_home(module, name, depth=0):
    """Follow re-exports: the (path, name) where ``name`` is a top-level def, or None."""
    path = module_path(module)
    if path is None or depth > 3:
        return None
    tree = tree_of(path)
    if top_level_function(tree, name) is not None:
        return path, name
    onward = imports_of(tree.body, path).get(name)
    return resolve_home(onward[0], onward[1], depth + 1) if onward else None


def shared_task_name(function):
    for decorator in function.decorator_list:
        if isinstance(decorator, ast.Call):
            for keyword in decorator.keywords:
                if keyword.arg == "name" and isinstance(keyword.value, ast.Constant):
                    return keyword.value.value
    return ""


@lru_cache(maxsize=None)
def thin_wrapper(operation):
    """The Delegation of ``path::name`` or None when it is not a thin wrapper."""
    path, _, name = operation.partition("::")
    if not path.endswith(".py") or "." in name:
        return None
    tree = tree_of(path)
    function = top_level_function(tree, name)
    if function is None or function.args.vararg or function.args.kwarg:
        return None
    statements = [s for s in function.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
    local = imports_of([s for s in statements if isinstance(s, ast.ImportFrom)], path)
    rest = [s for s in statements if not isinstance(s, ast.ImportFrom)]
    if len(rest) != 1 or not isinstance(rest[0], (ast.Return, ast.Expr)):
        return None
    call = rest[0].value
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)):
        return None
    arguments = [*function.args.posonlyargs, *function.args.args, *function.args.kwonlyargs]
    parameters = {a.arg for a in arguments}
    if "self" in parameters or any(k.arg is None for k in call.keywords):
        return None
    constants = constants_of(tree)
    if not all(plain(a, parameters, constants) for a in [*call.args, *(k.value for k in call.keywords)]):
        return None
    called = call.func.id
    if called in local:
        source = local[called]
    elif called in imports_of(tree.body, path):
        source = None  # patched through the wrapper module's own namespace below
    elif top_level_function(tree, called) is not None:
        source = (package_of(path) + "." + path.rsplit("/", 1)[-1].removesuffix(".py"), called)
    else:
        return None
    if source is not None:
        module, original = source
        patch_module, patch_attr = module, original
    else:
        module, original = imports_of(tree.body, path)[called]
        patch_module, patch_attr = path.removesuffix(".py").replace("/", "."), called
    home = resolve_home(module, original)
    if home is None:
        return None
    defaults = len(function.args.defaults)
    positional = [*function.args.posonlyargs, *function.args.args]
    flagged = [(a.arg, i >= len(positional) - defaults) for i, a in enumerate(positional)]
    flagged += [(a.arg, d is not None) for a, d in zip(function.args.kwonlyargs, function.args.kw_defaults)]
    return Delegation(operation, home[0] + "::" + home[1], patch_module, patch_attr,
                      isinstance(rest[0], ast.Return), tuple(flagged), tuple(call.args),
                      tuple((k.arg, k.value) for k in call.keywords), shared_task_name(function))


def is_task(function):
    return any("task" in ast.unparse(d) for d in function.decorator_list)


def beat_function(task):
    """The ``path::name`` of the function registered under Beat task name ``task``, or None."""
    module, _, leaf = task.rpartition(".")
    path = module_path(module)
    if path is None:
        return None
    tree = tree_of(path)
    function = top_level_function(tree, leaf)
    if function is not None and is_task(function) and shared_task_name(function) in ("", task):
        return path + "::" + leaf
    for node in tree.body:  # a task registered under an explicit name=
        if isinstance(node, ast.FunctionDef) and shared_task_name(node) == task:
            return path + "::" + node.name
    return None
