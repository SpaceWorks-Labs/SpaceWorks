"""Round-2 row-lock proofs for D03 (CENSUS-D03-CLOSE round 2). Source-derived on every run.

Question answered: "is the row this `.save()`/`.update()` writes the one this transaction locked with
`select_for_update()`?" Django raises TransactionManagementError when a `select_for_update()` queryset is
evaluated in autocommit mode, so an evaluated lock statement that is not inside a lexical atomic block can only
run inside a caller's transaction, which stays open until the whole function returns.

  locked_name  every binding of the receiver is an evaluated lock (direct, through a forwarding helper or an
               undecorated `self.` method defined once repo-wide, a `for r in <locked queryset>` loop,
               `list(<locked queryset>)[i]`, or a mapping built from one); one binding dominates the write;
               no binding sits in an atomic block that has already closed; no pk/id rewrite; no commit or
               rollback call in the function.
  param        the receiver is an undecorated function/private-method parameter that is never rebound, the
               function is defined once repo-wide, is only ever called (never aliased, passed or named in a
               string), and EVERY call passes a Name that is itself locked by this same proof (adapters/d03_params.py).
The writer's own frame must hold a lexical atomic block (decorator or `with`) that encloses BOTH the lock and the
write; a caller's transaction is a promise, not a proof. A helper that opens its own atomic block is refused
outright: that block closes (or nests) before the caller's write, so it does not carry the lock.
They never certify admission/aggregate logic or the loser's error mapping.
"""
import ast
from types import SimpleNamespace

from tests.census.adapters.d03_locks import QUERY, ROW, LockSources, bound_name
from tests.census.adapters.d03_callgraph import occurrences
from tests.census.source_census_D03 import dotted

ROWS, MAP, TUPLE = "locked_rows", "locked_map", "tuple"
COMMIT_CALLS = {"commit", "rollback", "set_autocommit", "set_rollback"}
SEQUENCES = {"list", "tuple", "sorted", "reversed"}


def proof():
    import tests.census.proof_census_D03 as module
    return module


def flow():
    import tests.census.adapters.d03_flow as module
    return module


def params(func):
    return [a.arg for a in [*func.args.posonlyargs, *func.args.args, *func.args.kwonlyargs]]


def opens_atomic(helper, nested=False):
    """The helper opens an atomic block. `nested`: a plain default-database block is only a savepoint inside the
    caller's transaction, which a normal return releases without dropping the lock, so it does not count."""
    return any(isinstance(n, ast.With) and any(dotted(i.context_expr).startswith("transaction.atomic")
                                               and not (nested and proof().atomic_expression(i.context_expr)
                                                        and not carries_lock(n)) for i in n.items)
               for n in ast.walk(helper))


def carries_lock(block):
    """The block takes a lock or returns from inside it: that lock belongs to the helper's own block (a released
    lock when the block is not a savepoint), so a helper like that is never forwarded as the caller's lock."""
    return any(isinstance(n, ast.Return) or (isinstance(n, ast.Attribute) and n.attr == "select_for_update")
               for n in ast.walk(block))


class Resolver(LockSources):
    """LockSources plus `self.` helpers, atomic-opening helpers, sequences, mappings and `get_object_or_404`."""

    def __init__(self, trees=None):
        super().__init__(trees)
        self.opened_atomic = self.nested_ok = False

    def expression(self, expr, path, tree, owner, values=None, seen=()):
        values = values or {}
        if len(seen) > 8:
            return None
        sub = lambda e: self.expression(e, path, tree, owner, values, seen)  # noqa: E731
        if isinstance(expr, ast.Subscript):
            return ROW if sub(expr.value) in {ROWS, MAP} else None
        if isinstance(expr, ast.Tuple) and not any(isinstance(e, ast.Starred) for e in expr.elts):
            return (TUPLE, *[sub(e) for e in expr.elts])
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr == "get_or_create"                 and sub(expr.func.value) == QUERY:
            return (TUPLE, ROW, None)  # `.select_for_update().get_or_create()`: a found row is locked, a new one is unseen
        if isinstance(expr, ast.DictComp) and len(expr.generators) == 1 and isinstance(expr.value, ast.Name):
            gen = expr.generators[0]
            ok = isinstance(gen.target, ast.Name) and gen.target.id == expr.value.id and not gen.ifs
            return MAP if ok and sub(gen.iter) in {QUERY, ROWS} else None
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id in SEQUENCES:
            return ROWS if len(expr.args) == 1 and not expr.keywords and sub(expr.args[0]) in {QUERY, ROWS} else None
        if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute):
            receiver = expr.func.value
            if expr.func.attr in {"get", "pop"} and len(expr.args) == 1 and sub(receiver) == MAP:
                return ROW
            if isinstance(receiver, ast.Name) and receiver.id in {"self", "cls"}:
                return self.method_result(expr, path, tree, owner, values, seen)
        if isinstance(expr, ast.Call) and self.module_target(expr, path, tree, owner):
            return self.module_helper(expr, path, tree, owner, values, seen)
        return super().expression(expr, path, tree, owner, values, seen)

    def module_target(self, expr, path, tree, owner):
        name = bound_name(expr.func, path, tree, owner)
        if not name or name == "django.shortcuts.get_object_or_404":
            return None
        module, _, function = name.rpartition(".")
        target_path = module.replace(".", "/") + ".py"
        for _ in range(3):  # follow `from .sibling import function` barrels
            target = self.tree(target_path)
            if target is None:
                return None
            matches = [n for n in target.body if isinstance(n, ast.FunctionDef) and n.name == function]
            if len(matches) == 1:
                return name, target_path, target, matches[0]
            hops = [n for n in target.body if isinstance(n, ast.ImportFrom)
                    if any(a.name == function and not a.asname for a in n.names)]
            if len(hops) != 1 or matches:
                return None
            package = target_path.split("/")[:-1]
            base = package[:len(package) - hops[0].level + 1] if hops[0].level else []
            target_path = "/".join([*base, *(hops[0].module.split(".") if hops[0].module else [])]) + ".py"
        return None

    def module_helper(self, expr, path, tree, owner, values, seen):
        name, target_path, target, helper = self.module_target(expr, path, tree, owner)
        if name in seen or helper.decorator_list:
            return None
        return self.call_helper(helper, expr, target_path, target, (path, tree, owner), values, (*seen, name), 0)

    def method_result(self, expr, path, tree, owner, values, seen):
        """`self.m(...)`: the method is defined exactly once in the repo, so dispatch cannot reach an override."""
        name = expr.func.attr
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and owner in ast.walk(n)]
        matches = [n for c in classes for n in c.body if isinstance(n, ast.FunctionDef) and n.name == name]
        if len(matches) != 1 or matches[0].decorator_list or name in seen or occurrences()[0][name] != 1:
            return None
        return self.call_helper(matches[0], expr, path, tree, (path, tree, owner), values, (*seen, name), 1)

    def call_helper(self, helper, expr, target_path, target, caller, values, seen, skip):
        for node in ast.walk(helper):
            if node is helper:
                continue
            if isinstance(node, (ast.Yield, ast.YieldFrom, ast.Await, ast.AsyncWith, ast.FunctionDef, ast.Lambda)):
                return None
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in COMMIT_CALLS:
                return None
            if isinstance(node, ast.Attribute) and node.attr in {"pk", "id"} and isinstance(node.ctx, (ast.Store, ast.Del)):
                return None
            if isinstance(node, ast.Try) and not all(h.body and isinstance(h.body[-1], ast.Raise) for h in node.handlers):
                return None  # a swallowing handler could hand back a row whose savepoint (and lock) was rolled back
        positional = [*helper.args.posonlyargs, *helper.args.args][skip:]
        if helper.args.vararg or len(expr.args) > len(positional) or (helper.args.kwarg and not filter_only(helper)):
            return None
        if any(isinstance(a, ast.Starred) for a in expr.args) or any(k.arg is None for k in expr.keywords):
            return None
        arguments = {arg.arg: value for arg, value in zip(positional, expr.args)}
        if arguments.keys() & {k.arg for k in expr.keywords}:
            return None
        named = {a.arg for a in [*positional, *helper.args.kwonlyargs]}
        # a `**lookup` parameter only ever feeds `.filter/.get/.exclude(**lookup)`: extra keywords add no binding
        arguments.update({k.arg: k.value for k in expr.keywords if not helper.args.kwarg or k.arg in named})
        c_path, c_tree, c_owner = caller
        forwarded = {key: self.expression(v, c_path, c_tree, c_owner, values, seen) for key, v in arguments.items()}
        returns = [n for n in ast.walk(helper) if isinstance(n, ast.Return)]
        if not returns or any(n.value is None for n in returns) or opens_atomic(helper, self.nested_ok):
            return None
        # `lock=True` switch helpers (adapters/d03_flags.py): fold the literal-True switch, else fall through.
        switches = {key for key, value in arguments.items() if isinstance(value, ast.Constant) and value.value is True}
        if switches and len(returns) == 1:
            from tests.census.adapters.d03_flags import flag_value
            folded = flag_value(self, helper, switches, forwarded, target_path, target, seen)
            if folded is not None:
                return folded
        if opens_atomic(helper, self.nested_ok):
            return None  # a helper's own atomic block closes (or nests) before the caller's write: not carried
        results = {self.expression(n.value, target_path, target, helper, forwarded, seen) for n in returns}
        return results.pop() if len(results) == 1 and None not in results else None


def filter_only(helper):
    """The helper's `**kwargs` parameter is used only as `**name` in filter/get/exclude calls (a lookup)."""
    name = helper.args.kwarg.arg
    uses = [n for n in ast.walk(helper) if isinstance(n, ast.Name) and n.id == name]
    splats = [k for n in ast.walk(helper) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
              and n.func.attr in {"filter", "get", "exclude"} for k in n.keywords
              if k.arg is None and isinstance(k.value, ast.Name) and k.value.id == name]
    return bool(uses) and len(uses) == len(splats)


def target_kind(resolver, store, parents, path, root, owner):
    """(statement, kind) for the Assign that binds `store` as a Name or as one slot of a tuple target."""
    holder = parents[store]
    if isinstance(holder, ast.Assign) and len(holder.targets) == 1 and holder.targets[0] is store:
        return holder, resolver.expression(holder.value, path, root, owner)
    if isinstance(holder, ast.Tuple) and isinstance(parents.get(holder), ast.Assign) and parents[holder].targets == [holder]             and not any(isinstance(e, ast.Starred) for e in holder.elts):
        value = resolver.expression(parents[holder].value, path, root, owner)
        slot = next(i for i, e in enumerate(holder.elts) if e is store)
        if isinstance(value, tuple) and value[:1] == (TUPLE,) and len(value) == len(holder.elts) + 1:
            return parents[holder], value[slot + 1]
    return None, None


def scope_ok(lock_node, site, resolver):
    """The lock was taken in a transaction that is still open at the write."""
    p = proof()
    from tests.census.adapters.d03_cmscope import atomic_scope as frame
    lock_scope, write_scope = frame(lock_node, site), frame(site.node, site)
    # Round 3 (coordinator fix): the transaction must be lexical in THIS frame and enclose both the lock and the
    # write. "No atomic here, so the caller's transaction must be open" is a caller promise, not a proof.
    relaxed = getattr(site, "caller_atomic", False)  # no lexical atomic here: every caller opened the transaction
    if resolver.opened_atomic or ((write_scope is None or lock_scope is None) and not relaxed):
        return False
    return lock_scope is write_scope or lock_scope in set(p.ancestors(site.node, site.parents))


def make_site(node, owner, parents, path):
    return SimpleNamespace(node=node, owner=owner, parents=parents, path=path)


def root_of(node, parents):
    while node in parents:
        node = parents[node]
    return node


def locked_name(site, name, depth=0, seen=()):
    """Every binding of `name` visible at `site.node` is a lock taken in a still-open transaction."""
    p, owner, parents = proof(), site.owner, site.parents
    if not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)) or not p.default_database(site.node):
        return False
    if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in COMMIT_CALLS
           for n in ast.walk(owner)) or flow().rebinds_attribute(owner, name):
        return False
    stores = [n for n in ast.walk(owner) if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))]
    if name in params(owner):
        from tests.census.adapters.d03_params import param_locked
        return (not stores and param_locked(owner, site.path, name, isinstance(parents.get(owner), ast.Module), depth, seen,
                                            getattr(site, "caller_atomic", False)))
    root, dominating = root_of(owner, parents), False
    resolver = Resolver({site.path: root})
    resolver.nested_ok = getattr(site, "nested_ok", False)
    if reaching_lock(site, name, stores, resolver, root):
        return True
    for store in stores:
        holder = parents[store]
        if isinstance(holder, (ast.Assign, ast.Tuple)):
            statement, kind = target_kind(resolver, store, parents, site.path, root, owner)
            if kind != ROW or not scope_ok(statement, site, resolver):
                return False
            dominating = dominating or flow().guarded_dominates(statement, site.node, parents)
        elif isinstance(holder, ast.For) and holder.target is store:
            if resolver.expression(holder.iter, site.path, root, owner) not in {QUERY, ROWS}:
                return False
            if not any(site.node is n for stmt in holder.body for n in ast.walk(stmt)):
                return False  # the write must sit in the loop body, where the loop variable is the locked row
            if not scope_ok(holder.iter, site, resolver):
                return False
            dominating = True
        else:
            return False
    return dominating and bool(stores)


def reaching_lock(site, name, stores, resolver, root):
    """A lock assignment that dominates the write with no other binding of the name in between: every execution
    that reaches the write has just run that statement, so earlier or later bindings cannot reach it."""
    owner, parents = site.owner, site.parents
    end = (site.node.lineno, site.node.col_offset)
    for store in stores:
        statement, kind = target_kind(resolver, store, parents, site.path, root, owner)
        if kind != ROW or not flow().guarded_dominates(statement, site.node, parents) or not scope_ok(statement, site, resolver):
            continue
        start = (statement.end_lineno, statement.end_col_offset)
        if any(other is not store and start <= (other.lineno, other.col_offset) < end for other in stores):
            continue
        return True
    return False
