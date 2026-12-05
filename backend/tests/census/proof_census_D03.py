"""Deliberately narrow AST certificates: lexical atomic + same receiver lock.

No certificate is issued for a caller promise, a lock in a sibling branch, a
lazy unevaluated queryset, raw SQL, or merely finding select_for_update nearby.
Those sites stay visible in the separately pinned unresolved-site register.
"""
import ast

from tests.census.source_census_D03 import dotted


def ancestors(node, parents):
    while node in parents:
        node = parents[node]
        yield node


def default_database(call):
    for keyword in call.keywords:
        if keyword.arg is None:
            return False
        if keyword.arg == "using" and not (
                isinstance(keyword.value, ast.Constant) and keyword.value.value in {None, "default"}):
            return False
    return True


def atomic_expression(expr):
    if dotted(expr) == "transaction.atomic":
        return True
    return (isinstance(expr, ast.Call) and dotted(expr.func) == "transaction.atomic"
            and not expr.args and default_database(expr))


def atomic_scope(node, site):
    for parent in ancestors(node, site.parents):
        if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if parent is not site.owner:
                return None
            if any(atomic_expression(d) for d in parent.decorator_list):
                return parent
            return None
        if isinstance(parent, ast.With):
            if any(isinstance(item.context_expr, ast.Call) and atomic_expression(item.context_expr)
                   for item in parent.items):
                return parent
    return None


def queryset_chain(node):
    """Follow only the receiver spine, never nested arguments or subqueries."""
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
        yield node
        node = node.func.value


def evaluated_lock(expr):
    if not isinstance(expr, ast.Call) or not isinstance(expr.func, ast.Attribute):
        return False
    if expr.func.attr not in {"get", "first", "last"}:
        return False
    chain = list(queryset_chain(expr))
    # A helper call can hide .using('replica') or an arbitrary query transform.
    # The interprocedural adapter must resolve that source before certifying it.
    from tests.census.adapters.d03_locks import TRANSFORMS
    root = chain[-1].func.value
    if not isinstance(root, ast.Attribute) or root.attr != "objects":
        return False
    if any(call.func.attr not in TRANSFORMS | {"using", "db_manager", "select_for_update", "get", "first", "last"}
           for call in chain):
        return False
    for call in chain:
        if call.func.attr in {"using", "db_manager"} and (
                len(call.args) != 1 or not isinstance(call.args[0], ast.Constant) or call.args[0].value != "default"):
            return False
        if call.func.attr in {"values", "values_list", "raw"}:
            return False
    for call in chain:
        if call.func.attr == "select_for_update":
            options = {k.arg: k.value for k in call.keywords}
            if None in options:
                return False
            # of=("other",) locks a joined row, not the instance being saved.
            if "of" in options and dotted(options["of"]) not in {"('self',)", "['self']"}:
                return False
            return True
    return False


def dominates(before, after, parents):
    """Require both statements to share a sequential block, with before first."""
    chain = [after, *ancestors(after, parents)]
    for parent in chain:
        for _, value in ast.iter_fields(parent):
            if not isinstance(value, list) or before not in value:
                continue
            for child in chain:
                if child in value:
                    return value.index(before) < value.index(child)
    return False


def locked_assignment(site, evaluate=evaluated_lock, dom=dominates):
    scope = atomic_scope(site.node, site)
    if not site.receiver.isidentifier() or scope is None or not default_database(site.node):
        return False
    for node in ast.walk(site.owner):
        if not isinstance(node, ast.Assign) or not dom(node, site.node, site.parents):
            continue
        if not any(isinstance(t, ast.Name) and t.id == site.receiver for t in node.targets):
            continue
        if atomic_scope(node, site) is not scope:
            continue
        expr = node.value
        if not evaluate(expr):
            continue
        # Refuse aliases subsequently rebound, even if one branch is safe.
        start, end = (node.end_lineno, node.end_col_offset), (site.node.lineno, site.node.col_offset)
        intervening = [n for n in ast.walk(site.owner)
                       if start <= (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)) < end]
        if any(isinstance(n, ast.Name) and n.id == site.receiver and isinstance(n.ctx, (ast.Store, ast.Del)) for n in intervening):
            continue
        if any(isinstance(n, ast.Call) and dotted(n.func) in {
                "transaction.commit", "transaction.rollback", "transaction.set_autocommit", "transaction.set_rollback"}
               for n in intervening):
            continue
        if any(isinstance(n, ast.Attribute) and dotted(n.value) == site.receiver
               and n.attr in {"pk", "id"} and isinstance(n.ctx, (ast.Store, ast.Del)) for n in intervening):
            continue
        return True
    return False


def database_expression(site):
    """F updates must derive EACH written sensitive value from that SAME field."""
    if not isinstance(site.node.func, ast.Attribute) or site.kind not in {"update", "aupdate"} or "<dynamic>" in site.fields:
        return False
    for keyword in site.node.keywords:
        if keyword.arg not in site.fields:
            continue
        # Presence inside a Case branch or Python conditional is insufficient:
        # another branch can still write a stale Python value.
        value = keyword.value
        if isinstance(value, ast.BinOp) and isinstance(value.op, (ast.Add, ast.Sub)):
            if not isinstance(value.right, ast.Constant) or type(value.right.value) not in {int, float}:
                return False
            value = value.left
        if not (isinstance(value, ast.Call) and dotted(value.func) in {"F", "models.F"}
                and len(value.args) == 1 and not value.keywords
                and isinstance(value.args[0], ast.Constant) and value.args[0].value == keyword.arg):
            return False
    return bool(site.fields)


def conditional_update(site):
    """Literal/choice equality on EVERY written field is a local CAS certificate.

    pk/id, range predicates, lease hints and unrelated filters do not qualify.
    A CAS still needs domain tests for affected-row handling and multirow invariants.
    """
    if not isinstance(site.node.func, ast.Attribute) or site.kind not in {"update", "aupdate"} or "<dynamic>" in site.fields:
        return False
    from tests.census.adapters.d03_constants import UNKNOWN, literal
    guarded = set()
    for call in queryset_chain(site.node.func.value):
        if not isinstance(call.func, ast.Attribute) or call.func.attr != "filter":
            continue
        for key in call.keywords:
            if key.arg not in site.fields:
                continue
            written = next((k.value for k in site.node.keywords if k.arg == key.arg), None)
            before, after = literal(site, key.value), literal(site, written)
            if (before is not UNKNOWN and after is not UNKNOWN
                    and type(before) is type(after) and before != after):
                guarded.add(key.arg)
    return bool(site.fields) and set(site.fields) <= guarded


def certificate(site):
    if locked_assignment(site):
        return "lexical_atomic_same_row"
    if database_expression(site):
        return "same_column_F_expression"
    if conditional_update(site):
        return "same_column_conditional_update"
    from tests.census.adapters.d03_locks import locked_result
    if locked_assignment(site, lambda expr: locked_result(site, expr)):
        return "lexical_atomic_forwarded_row"
    # Family certificates (adapters/d03_families.py): each is backed by a named two-session race test.
    from tests.census.adapters.d03_families import family_certificate
    from tests.census.adapters.d03_flow import flow_certificate
    from tests.census.adapters.d03_closure import closure_certificate
    from tests.census.adapters.d03_round2 import round2_certificate
    from tests.census.adapters.d03_callers import callers_certificate
    return (family_certificate(site) or flow_certificate(site) or closure_certificate(site)
            or round2_certificate(site) or callers_certificate(site))
