"""Parameter and transaction-entry proofs for D03 (moved out of d03_rowlocks.py; round 3 interprocedural).

  param_locked   the receiver is an undecorated function/method parameter that is never rebound, the function is only
                 ever called, and EVERY call passes a Name that is locked by `d03_rowlocks.locked_name`.
                 Strict mode (the round-2 rule): the caller holds a lexical atomic block, depth <= 4, private methods.
                 Relaxed mode (`site.caller_atomic`): the caller may instead run in a transaction every one of ITS
                 callers opened (`atomic_entry`), public methods of plain model classes qualify, and a `self`
                 receiver is the object the call is made on; depth <= MAX_DEPTH.
  atomic_entry   every resolved call of the function sits in a lexical atomic block or in a function that is itself
                 atomic_entry (depth <= MAX_DEPTH); no unresolved reference, decorator, callback, lambda or commit call.
Any unresolved or unlocked caller refuses. Entry points (views, tasks, signal handlers) have no resolved callers,
so they never qualify.
"""
import ast
from functools import lru_cache

from tests.census.source_census_D03 import census, dotted

MAX_DEPTH = 6
COMMIT_CALLS = {"commit", "rollback", "set_autocommit", "set_rollback"}
MODEL_HOOKS = {"save", "delete", "clean", "full_clean", "validate_unique", "refresh_from_db", "get_absolute_url"}


@lru_cache(maxsize=8)
def tree_parents(path):
    return {c: pr for pr in ast.walk(census()[0][path]) for c in ast.iter_child_nodes(pr)}


def call_argument(call, names, param, skip):
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    keyword = [k.value for k in call.keywords if k.arg == param]
    index = names.index(param) - skip if param in names and names.index(param) >= skip else None
    positional = call.args[index] if index is not None and index < len(call.args) else None
    if positional is not None and keyword:
        return None
    return positional if positional is not None else (keyword[0] if len(keyword) == 1 else None)


def call_sites(func, path, module_level):
    """(plain calls, other references): import-resolved for module functions, repo-wide unique name otherwise."""
    from tests.census.adapters.d03_callgraph import callers, occurrences
    if module_level:
        return callers(func, path)
    defs, found = occurrences()
    if defs[func.name] != 1:
        return [], 1
    return [(p, c) for p, _, c in found.get(func.name, ()) if c is not None], sum(c is None for _, _, c in found.get(func.name, ()))


def callable_method(func, parents, relaxed):
    """May every caller of this method be found by name? Private always; public only on a plain model class."""
    if func.name.startswith("__"):
        return False
    if func.name.startswith("_"):
        return True
    cls = parents.get(func)
    if not relaxed or not isinstance(cls, ast.ClassDef) or func.name in MODEL_HOOKS or func.name.startswith("get_"):
        return False
    return all(dotted(base).rsplit(".", 1)[-1].endswith("Model") for base in cls.bases)


def frame_of(call, parents):
    return next((a for a in _up(call, parents) if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))), None)


def _up(node, parents):
    while node in parents:
        node = parents[node]
        yield node


def caller_atomic_ok(call, caller, path, parents, depth, seen):
    """The call runs inside a transaction: a lexical atomic block, or a caller-opened one (`atomic_entry`)."""
    from tests.census.adapters.d03_cmscope import atomic_scope
    from tests.census.adapters.d03_rowlocks import make_site
    if atomic_scope(call, make_site(call, caller, parents, path)) is not None:
        return True
    return atomic_entry(caller, path, isinstance(parents.get(caller), ast.Module), depth + 1, seen)


def atomic_entry(func, path, module_level, depth=0, seen=()):
    """Every execution of `func` happens inside a transaction one of its callers opened."""
    if (func.name, path) in seen or depth > MAX_DEPTH or func.decorator_list or not isinstance(func, ast.FunctionDef):
        return False
    if path not in census()[0] or func not in tree_parents(path):
        return False  # a snippet or edited copy is not the repository function whose callers were resolved
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in COMMIT_CALLS for n in ast.walk(func)):
        return False
    parents = tree_parents(path)
    names = [a.arg for a in func.args.posonlyargs + func.args.args]
    if names[:1] in (["self"], ["cls"]) and not callable_method(func, parents, True):
        return False
    calls, loose = call_sites(func, path, module_level)
    if loose or not calls:
        return False
    for call_path, call in sorted(calls, key=lambda item: (item[0], item[1].lineno)):
        call_parents = tree_parents(call_path)
        caller = frame_of(call, call_parents)
        if not isinstance(caller, ast.FunctionDef) or not caller_atomic_ok(
                call, caller, call_path, call_parents, depth, (*seen, (func.name, path))):
            return False
    return True


def param_locked(func, path, param, module_level, depth, seen, relaxed=False):
    from tests.census.adapters.d03_rowlocks import locked_name, make_site
    if (func.name, param, path) in seen or func.decorator_list or depth > (MAX_DEPTH if relaxed else 4):
        return False
    if path not in census()[0] or func not in tree_parents(path):
        return False
    parents = tree_parents(path)
    names = [a.arg for a in [*func.args.posonlyargs, *func.args.args]]
    method = names[:1] in (["self"], ["cls"])
    if method and not callable_method(func, parents, relaxed):
        return False
    calls, loose = call_sites(func, path, module_level)
    if loose or not calls:
        return False
    for call_path, call in sorted(calls, key=lambda item: (item[0], item[1].lineno)):
        call_parents = tree_parents(call_path)
        caller = frame_of(call, call_parents)
        if method and not relaxed and not (isinstance(call.func, ast.Attribute) and dotted(call.func.value) in {"self", "cls"}):
            return False
        if method and param == names[0]:
            arg = call.func.value if relaxed and param == "self" and isinstance(call.func, ast.Attribute) else None
        else:
            arg = call_argument(call, names, param, 1 if method else 0)
        if not isinstance(caller, (ast.FunctionDef, ast.AsyncFunctionDef)) or not isinstance(arg, ast.Name):
            return False
        pseudo = make_site(call, caller, call_parents, call_path)
        pseudo.caller_atomic = pseudo.nested_ok = relaxed
        if not locked_name(pseudo, arg.id, depth + 1, (*seen, (func.name, param, path))):
            return False
        if relaxed and not caller_atomic_ok(call, caller, call_path, call_parents, depth, seen):
            return False
    return True
