"""Atomic frames opened by a repo context manager (D03 round 3). The helper's body is read, never its name.

`with helper(...):` counts as a lexical atomic block when `helper` resolves (imports only) to a repo generator
decorated by `contextmanager` (plus decorators proven transparent) every `yield` of which sits inside
  - `with transaction.atomic():` (plain, default database), or
  - `with ExitStack() as s:` after an unconditional top-level `s.enter_context(transaction.atomic())`, or
  - `with other_helper(...)` proven the same way (depth <= 3),
and no `try` between that block and the yield swallows an exception. A transparent decorator is a function whose
nested `@contextmanager` wrapper yields inside `with <the decorated function>(...)` and whose every return is that
wrapper, or a call of a function that returns its own first parameter.
"""
import ast

from tests.census.source_census_D03 import dotted

CM = {"contextmanager", "contextlib.contextmanager"}


def proof():
    import tests.census.proof_census_D03 as module
    return module


def resolve(expr, path, tree, owner):
    from tests.census.adapters.d03_rowlocks import Resolver
    call = expr if isinstance(expr, ast.Call) else ast.Call(func=expr, args=[], keywords=[])
    try:
        return Resolver({path: tree}).module_target(call, path, tree, owner)
    except (AttributeError, KeyError):
        return None


def inside(node, parents, stop):
    while node in parents:
        node = parents[node]
        if node is stop:
            return
        yield node


def yields(func, parents):
    return [n for n in ast.walk(func) if isinstance(n, (ast.Yield, ast.YieldFrom))
            and not any(isinstance(a, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)) for a in inside(n, parents, func))]


def swallows(chain):
    return any(isinstance(a, ast.Try) and not all(h.body and isinstance(h.body[-1], ast.Raise) for h in a.handlers)
               for a in chain)


def item_atomic(item, block, node, path, tree, func, depth):
    expr = item.context_expr
    if proof().atomic_expression(expr):
        return True
    if not isinstance(expr, ast.Call):
        return False
    if dotted(expr.func).rsplit(".", 1)[-1] == "ExitStack" and isinstance(item.optional_vars, ast.Name):
        stack = item.optional_vars.id
        top = next((s for s in block.body if node is s or node in ast.walk(s)), None)
        for stmt in block.body[:block.body.index(top)] if top is not None else ():
            call = stmt.value if isinstance(stmt, ast.Expr) else None
            if isinstance(call, ast.Call) and dotted(call.func) == f"{stack}.enter_context" and len(call.args) == 1:
                arg = call.args[0]
                if proof().atomic_expression(arg):
                    return True
                found = resolve(arg, path, tree, func) if isinstance(arg, ast.Call) else None
                if found and depth < 3 and gen_atomic(found[3], found[1], found[2], depth + 1):
                    return True
        return False
    found = resolve(expr, path, tree, func)
    return bool(found) and depth < 3 and gen_atomic(found[3], found[1], found[2], depth + 1)


def transparent(deco, path, tree, owner, depth):
    found = resolve(deco, path, tree, owner)
    if not found or depth > 3:
        return False
    func = found[3]
    if func.decorator_list or not func.args.args:
        return False
    param = func.args.args[0].arg
    parents = {c: p for p in ast.walk(func) for c in ast.iter_child_nodes(p)}
    inner = [n for n in ast.walk(func) if isinstance(n, ast.FunctionDef) and n is not func
             and [dotted(d) for d in n.decorator_list][:1] and dotted(n.decorator_list[0]) in CM]
    returns = [n for n in ast.walk(func) if isinstance(n, ast.Return) and not any(
        isinstance(a, ast.FunctionDef) for a in inside(n, parents, func))]
    if len(inner) != 1 or not returns:
        return False
    wrapped = inner[0]
    parents = {c: p for p in ast.walk(wrapped) for c in ast.iter_child_nodes(p)}
    ok = bool(yields(wrapped, parents)) and all(
        any(isinstance(a, ast.With) and any(isinstance(i.context_expr, ast.Call) and dotted(i.context_expr.func) == param
                                            for i in a.items) for a in inside(y, parents, wrapped))
        and not swallows(inside(y, parents, wrapped)) for y in yields(wrapped, parents))
    return ok and all(returns_wrapper(r.value, wrapped.name, path, tree, func, depth) for r in returns)


def returns_wrapper(value, name, path, tree, owner, depth):
    if isinstance(value, ast.Name):
        return value.id == name
    if not (isinstance(value, ast.Call) and len(value.args) == 1 and not value.keywords
            and isinstance(value.args[0], ast.Name) and value.args[0].id == name):
        return False
    found = resolve(value.func, path, tree, owner)
    helper = found[3] if found else None
    if helper is None or helper.decorator_list or not helper.args.args:
        return False
    rets = [n for n in ast.walk(helper) if isinstance(n, ast.Return)]
    return bool(rets) and all(isinstance(r.value, ast.Name) and r.value.id == helper.args.args[0].arg for r in rets)


def gen_atomic(func, path, tree, depth=0):
    decorators = [dotted(d) for d in func.decorator_list]
    if not decorators or decorators[-1] not in CM or not isinstance(func, ast.FunctionDef):
        return False
    if not all(transparent(d, path, tree, func, depth) for d in func.decorator_list[:-1]):
        return False
    parents = {c: p for p in ast.walk(func) for c in ast.iter_child_nodes(p)}
    ys = yields(func, parents)
    for node in ys:
        chain = list(inside(node, parents, func))
        if swallows(chain):
            return False
        if not any(isinstance(a, ast.With) and any(item_atomic(i, a, node, path, tree, func, depth) for i in a.items)
                   for a in chain):
            return False
    return bool(ys)


def atomic_scope(node, site):
    """`proof.atomic_scope` plus `with <proven atomic context manager>`: the With node, or None."""
    found = proof().atomic_scope(node, site)
    if found is not None:
        return found
    root = site.owner
    while root in site.parents:
        root = site.parents[root]
    for parent in inside(node, site.parents, site.owner):
        if isinstance(parent, ast.With) and any(isinstance(i.context_expr, ast.Call) and cm_item(i, parent, node, site, root)
                                                for i in parent.items):
            return parent
    return None


def cm_item(item, block, node, site, root):
    if not proof().default_database(item.context_expr):
        return False
    found = resolve(item.context_expr, site.path, root, site.owner)
    return bool(found) and gen_atomic(found[3], found[1], found[2])
