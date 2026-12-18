"""Source-derived row-lock forwarding, without importing product modules.

Only simple helpers whose every explicit return forwards a locked row/query
qualify. Unknown calls, rebinding, decorators and transaction scopes fail closed.
The caller must separately prove its atomic scope and receiver lifetime.
"""
import ast
from functools import lru_cache
from pathlib import PurePosixPath

from tests.census.source_census_D03 import BACKEND, dotted

PLAIN, QUERY, ROW = "default_query", "locked_query", "locked_row"
TRANSFORMS = {"all", "filter", "exclude", "order_by", "select_related", "prefetch_related",
              "only", "defer", "distinct", "none"}


@lru_cache(maxsize=None)
def source_tree(path):
    target = BACKEND / path
    return ast.parse(target.read_text(encoding="utf-8-sig")) if target.is_file() else None


def imports(path, tree, owner):
    """Resolve lexical imports only; never guess a function from its spelling."""
    result = {}
    package = list(PurePosixPath(path).parent.parts)
    for node in [*tree.body, *owner.body]:
        if isinstance(node, ast.ImportFrom):
            prefix = package[:len(package) - node.level + 1] if node.level else []
            module = ".".join([*prefix, *([node.module] if node.module else [])])
            for alias in node.names:
                if alias.name != "*":
                    result[alias.asname or alias.name] = f"{module}.{alias.name}".strip(".")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                result[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
    return result


def bindings(nodes, name):
    count = 0
    for node in nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            count += node.name == name
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            count += sum((a.asname or (a.name.split(".")[0] if isinstance(node, ast.Import) else a.name)) == name
                         for a in node.names)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            count += node.id == name
        else:
            count += bindings(ast.iter_child_nodes(node), name)
    return count


def bound_name(expr, path, tree, owner):
    name = dotted(expr)
    root, _, tail = name.partition(".")
    # Parameter/local bindings hide imports and module helpers.
    args = [*owner.args.posonlyargs, *owner.args.args, *owner.args.kwonlyargs]
    args += [arg for arg in (owner.args.vararg, owner.args.kwarg) if arg is not None]
    if root in {arg.arg for arg in args} or any(
            isinstance(n, ast.Name) and n.id == root and isinstance(n.ctx, (ast.Store, ast.Del))
            for n in ast.walk(owner)):
        return None
    if bindings(tree.body, root) + bindings(owner.body, root) != 1:
        return None
    imported = imports(path, tree, owner).get(root)
    if imported:
        return imported + ("." + tail if tail else "")
    if not tail and any(isinstance(n, ast.FunctionDef) and n.name == root for n in tree.body):
        return path.removesuffix(".py").replace("/", ".") + "." + root
    return None


def dominates(before, after, parents):
    chain = [after]
    while chain[-1] in parents:
        chain.append(parents[chain[-1]])
    return any(isinstance(value, list) and before in value and any(
        child in value and value.index(before) < value.index(child) for child in chain)
        for parent in chain for _, value in ast.iter_fields(parent))


def guarded_dominates(before, after, parents):
    """`dominates`, or `before` is a statement of a `try` body whose every handler ends in `raise`/`return`: control
    reaches whatever follows the whole `try` only after the body statement completed (D03 round 4)."""
    if dominates(before, after, parents):
        return True
    parent = parents.get(before)
    return (isinstance(parent, ast.Try) and before in parent.body and bool(parent.handlers)
            and all(h.body and isinstance(h.body[-1], (ast.Raise, ast.Return)) for h in parent.handlers)
            and dominates(parent, after, parents))


class LockSources:
    def __init__(self, trees=None):
        self.trees = trees or {}

    def tree(self, path):
        return self.trees[path] if path in self.trees else source_tree(path)

    def expression(self, expr, path, tree, owner, values=None, seen=()):
        values = values or {}
        if len(seen) > 8:
            return None
        if isinstance(expr, ast.Attribute) and expr.attr == "objects":
            return PLAIN
        if isinstance(expr, ast.Name):
            stores = [n for n in ast.walk(owner) if isinstance(n, ast.Name)
                      and n.id == expr.id and isinstance(n.ctx, (ast.Store, ast.Del))]
            if not stores:
                return values.get(expr.id)
            assignments = [n for n in ast.walk(owner) if isinstance(n, ast.Assign)
                           and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                           and n.targets[0].id == expr.id]
            if len(stores) != 1 or len(assignments) != 1:
                return None
            assignment = assignments[0]
            parents = {c: p for p in ast.walk(owner) for c in ast.iter_child_nodes(p)}
            if not guarded_dominates(assignment, expr, parents):
                return None
            return self.expression(assignment.value, path, tree, owner, values, (*seen, expr.id))
        if not isinstance(expr, ast.Call):
            return None
        if isinstance(expr.func, ast.Attribute):
            method = expr.func.attr
            if method in {"using", "db_manager"}:
                if len(expr.args) != 1 or not isinstance(expr.args[0], ast.Constant) or expr.args[0].value != "default":
                    return None
            base = self.expression(expr.func.value, path, tree, owner, values, seen)
            if method == "select_for_update":
                options = {k.arg: k.value for k in expr.keywords}
                if None in options:
                    return None
                if "of" in options and dotted(options["of"]) not in {"('self',)", "['self']"}:
                    return None
                if base in {PLAIN, QUERY}:
                    return QUERY
                # Round 3: `<queryset name or attribute>.select_for_update()` locks the rows of whatever queryset the
                # receiver is (a caller-supplied one, or a name rebound under `if lock:`). Only a QuerySet/Manager has
                # the method and the lock fails outside a transaction, so the rows it returns are locked; the
                # default-database rule stays with the writer (`default_database`), and a receiver that is itself a
                # call (`x.using('replica').select_for_update()`) is still refused.
                receiver = expr.func.value
                if isinstance(receiver, ast.Name) and any(
                        isinstance(a, ast.Assign) and any(isinstance(t, ast.Name) and t.id == receiver.id for t in a.targets)
                        and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                                and n.func.attr in {"using", "db_manager"} for n in ast.walk(a.value))
                        for a in ast.walk(owner)):
                    return None  # a local queryset pinned to another alias is not the default-database lock
                return QUERY if isinstance(receiver, (ast.Name, ast.Attribute)) else None
            if method in TRANSFORMS | {"using", "db_manager"} and base in {PLAIN, QUERY}:
                return base
            if method in {"get", "first", "last"} and base == QUERY:
                return ROW
        name = bound_name(expr.func, path, tree, owner)
        if name == "django.shortcuts.get_object_or_404" and expr.args:
            return ROW if self.expression(expr.args[0], path, tree, owner, values, seen) == QUERY else None
        if name is None or name in seen or any(k.arg is None for k in expr.keywords):
            return None
        module, _, function = name.rpartition(".")
        target_path = module.replace(".", "/") + ".py"
        target = self.tree(target_path)
        if target is None:
            return None
        matches = [n for n in target.body if isinstance(n, ast.FunctionDef) and n.name == function]
        if len(matches) != 1:
            return None
        helper = matches[0]
        # A savepoint rollback can release a returned lock. Complex helpers need
        # a separate proof rather than being certified by their name or suffix.
        if helper.decorator_list or any(isinstance(n, (ast.With, ast.Try, ast.TryStar, ast.Yield,
                ast.YieldFrom, ast.Await, ast.AsyncWith, ast.FunctionDef, ast.Lambda))
                for n in ast.walk(helper) if n is not helper):
            return None
        if any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr in {"commit", "rollback", "set_autocommit", "set_rollback"}
               for n in ast.walk(helper)):
            return None
        if any(isinstance(n, ast.Attribute) and n.attr in {"pk", "id"}
               and isinstance(n.ctx, (ast.Store, ast.Del)) for n in ast.walk(helper)):
            return None
        positional = [*helper.args.posonlyargs, *helper.args.args]
        if helper.args.vararg or helper.args.kwarg or len(expr.args) > len(positional):
            return None
        arguments = {arg.arg: value for arg, value in zip(positional, expr.args)}
        if arguments.keys() & {k.arg for k in expr.keywords}:
            return None
        arguments.update({k.arg: k.value for k in expr.keywords})
        forwarded = {key: self.expression(value, path, tree, owner, values, seen)
                     for key, value in arguments.items()}
        returns = [n for n in ast.walk(helper) if isinstance(n, ast.Return)]
        if not returns:
            return None
        results = {self.expression(n.value, target_path, target, helper, forwarded, (*seen, name)) for n in returns}
        return results.pop() if len(results) == 1 and None not in results else None


def locked_result(site, expr, sources=None):
    root = site.owner
    while root in site.parents:
        root = site.parents[root]
    sources = sources or LockSources({site.path: root})
    return sources.expression(expr, site.path, root, site.owner) == ROW
