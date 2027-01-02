"""Control-flow and call-graph certificates for D03 (round 2, wave 630).

Both are re-derived from source on every run; a code change that stops matching
drops the site back to uncertified. Neither inspects names, paths or comments.

  try_guarded_row   `try: row = Model.objects...select_for_update().get(...)` whose
                    every handler ends in raise/return, so control only reaches the
                    save after the lock statement completed (the plain resolver
                    cannot see a lock inside a try body). Same atomic scope,
                    same rebinding rules as `lexical_atomic_same_row`.
  caller_locked_row `row.save()` where `row` is a parameter of an undecorated
                    module-level function and EVERY reference to that function in
                    apps/config is a plain call whose argument is a row locked in
                    the caller's own atomic scope (or, recursively, a parameter
                    proven the same way, depth <= 3). The function name must be
                    defined once repo-wide and never appear as a string, a
                    callback, an alias import or inside a lambda. Test modules
                    are outside the census and are not callers.
Neither certifies admission/aggregate logic or the loser's error mapping.
"""
import ast
from collections import Counter, defaultdict
from functools import lru_cache
from types import SimpleNamespace

from tests.census.source_census_D03 import census

TRY_FAMILIES = {
    "try_guarded_row": ("test_try_guarded_lock_serialises_two_sessions",
                        "try: row = Model.objects.select_for_update().get() except E: raise; row.save() in one atomic scope"),
    "caller_locked_row": ("test_caller_locked_row_serialises_two_sessions",
                          "row.save() on a parameter; every caller passes a row it locked in its own atomic scope"),
    "all_bindings_locked_row": ("test_all_bindings_locked_serialises_two_sessions",
                                "row bound only by `row = <lock>` assignments, all in the site's atomic scope, one dominating it"),
}


def terminates(handler):
    return bool(handler.body) and isinstance(handler.body[-1], (ast.Raise, ast.Return))


def guarded_dominates(before, after, parents):
    from tests.census.proof_census_D03 import dominates
    if dominates(before, after, parents):
        return True
    parent = parents.get(before)
    return (isinstance(parent, ast.Try) and before in parent.body and all(terminates(h) for h in parent.handlers)
            and dominates(parent, after, parents))


def row_locked(site):
    """The row `site.receiver` was locked earlier in the same atomic scope (direct or via a forwarding helper)."""
    from tests.census.adapters.d03_locks import locked_result
    from tests.census.proof_census_D03 import evaluated_lock, locked_assignment
    return (locked_assignment(site, evaluated_lock, guarded_dominates)
            or locked_assignment(site, lambda expr: locked_result(site, expr), guarded_dominates))


def params(func):
    return [a.arg for a in [*func.args.args, *func.args.kwonlyargs]]


def rebinds(func, name):
    return any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))
               or (isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del))
                   and isinstance(n.value, ast.Name) and n.value.id == name and n.attr in {"pk", "id"})
               for n in ast.walk(func))


def candidate(site):
    from tests.census.proof_census_D03 import default_database
    owner = site.owner
    if site.kind != "save" or not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    if not isinstance(site.parents.get(owner), ast.Module) or owner.decorator_list or not default_database(site.node):
        return False
    if not site.receiver.isidentifier() or site.receiver not in params(owner) or rebinds(owner, site.receiver):
        return False
    return not any(isinstance(a, ast.Lambda) for a in ancestors(site.node, site.parents, owner))


def ancestors(node, parents, stop):
    while node in parents and node is not stop:
        node = parents[node]
        yield node


@lru_cache(maxsize=1)
def reference_index():
    """Name -> repo-wide definition count, call sites and non-call references, for candidate names only."""
    trees, _, sites = census()
    names = {s.owner.name for s in sites if candidate(s)}
    defs, calls, loose = Counter(), defaultdict(list), Counter()
    for path, tree in trees.items():
        parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        for node in ast.walk(tree):
            name = None
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs[node.name] += node.name in names
            elif isinstance(node, ast.Name) and node.id in names:
                name = node.id
            elif isinstance(node, ast.Attribute) and node.attr in names:
                name = node.attr
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    if alias.asname and alias.name.split(".")[-1] in names:
                        loose[alias.name.split(".")[-1]] += 1
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in names:
                loose[node.value] += 1
            if name:
                parent = parents.get(node)
                if isinstance(parent, ast.Call) and parent.func is node and isinstance(node.ctx, ast.Load):
                    calls[name].append((path, parent))
                else:
                    loose[name] += 1
        del parents
    return defs, calls, loose


@lru_cache(maxsize=4)
def tree_parents(path):
    tree = census()[0][path]
    return {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}


def argument(call, func, param):
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    keyword = [k.value for k in call.keywords if k.arg == param]
    names = [a.arg for a in func.args.args]
    index = names.index(param) if param in names else None
    positional = call.args[index] if index is not None and index < len(call.args) else None
    if positional is not None and keyword:
        return None
    return positional if positional is not None else (keyword[0] if len(keyword) == 1 else None)


def callers_lock(func, param, depth=0, seen=()):
    defs, calls, loose = reference_index()
    if depth > 3 or defs[func.name] != 1 or loose[func.name] or not calls[func.name] or (func.name, param) in seen:
        return False
    for path, call in calls[func.name]:
        parents = tree_parents(path)
        caller = next((a for a in ancestors(call, parents, None) if isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef,
                                                                                    ast.Lambda))), None)
        arg = argument(call, func, param)
        if not isinstance(caller, (ast.FunctionDef, ast.AsyncFunctionDef)) or not isinstance(arg, ast.Name):
            return False
        pseudo = SimpleNamespace(node=call, receiver=arg.id, owner=caller, parents=parents, path=path)
        if row_locked(pseudo):
            continue
        if (isinstance(parents.get(caller), ast.Module) and not caller.decorator_list and arg.id in params(caller)
                and not rebinds(caller, arg.id)
                and callers_lock(caller, arg.id, depth + 1, (*seen, (func.name, param)))):
            continue
        return False
    return True


def all_bindings_locked(site):
    """Every binding of the receiver is a locked-row assignment in the site's atomic scope, and one dominates it.

    Whichever binding reaches the save is then a row locked in this same transaction.
    """
    from tests.census.adapters.d03_locks import locked_result
    from tests.census.proof_census_D03 import atomic_scope, default_database, evaluated_lock
    scope = atomic_scope(site.node, site)
    if scope is None or not site.receiver.isidentifier() or not default_database(site.node):
        return False
    owner, name = site.owner, site.receiver
    stores = [n for n in ast.walk(owner) if isinstance(n, ast.Name) and n.id == name
              and isinstance(n.ctx, (ast.Store, ast.Del))]
    assigns = [n for n in ast.walk(owner) if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    if len(stores) < 2 or len(stores) != len(assigns) or rebinds_attribute(owner, name):
        return False
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
           and n.func.attr in {"commit", "rollback", "set_autocommit", "set_rollback"} for n in ast.walk(owner)):
        return False
    for node in assigns:
        if atomic_scope(node, site) is not scope:
            return False
        if not (evaluated_lock(node.value) or locked_result(site, node.value)):
            return False
    return any(guarded_dominates(node, site.node, site.parents) for node in assigns)


def rebinds_attribute(func, name):
    return any(isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)) and n.attr in {"pk", "id"}
               and isinstance(n.value, ast.Name) and n.value.id == name for n in ast.walk(func))


def flow_certificate(site):
    if site.kind in {"save", "update", "save_stock_change"} and site.receiver.isidentifier() and row_locked(site):
        # Plain-resolver wins are certified earlier; reaching here means only the try-guard made it dominate.
        return "try_guarded_row"
    if site.kind in {"save", "update", "save_stock_change"} and all_bindings_locked(site):
        return "all_bindings_locked_row"
    if candidate(site) and callers_lock(site.owner, site.receiver):
        return "caller_locked_row"
    return None
