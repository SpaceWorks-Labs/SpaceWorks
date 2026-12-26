"""ONE generic, source-derived projection for application decorators (D09 plan compiler).

Pure AST, no Django import: `derive(outer, inner_name)` takes the parsed top-level decorator function and
the name of the wrapper it returns, and either returns a `Shape` or a refusal string. The shape is the
reviewed contract, re-derived on every collection:

* the wrapper declares what it wraps (`@wraps(X)`), and X is called on EVERY success path exactly once:
  per nearest enclosing function, either a single call site, or several `return X(...)` sites followed by
  at most one later non-return site (a pass-through guard in front of the real call); never in a loop;
* before the call the wrapper only reads, locks or refuses: no ORM write verb anywhere in the decorator,
  and the listed post-commit hooks (`on_commit`, `record`, `emit`, ...) only AFTER the wrapped call;
* anything outside that shape refuses with its own fact naming the offending construct.

The wrapped function stays the owner the compiler walks; the wrapper adds no row, audit or hook of its own
beyond `Shape.post_effects`. Nothing here marks a mount proven: prove() still has to pass.
"""
import ast
from dataclasses import dataclass

WRITE_VERBS = frozenset({"save", "create", "delete", "update", "bulk_create", "bulk_update", "get_or_create",
                         "update_or_create", "execute", "executemany", "raw"})
HOOK_VERBS = frozenset({"on_commit", "record", "emit", "enqueue", "delay", "apply_async", "send", "send_mail"})
LOOPS = (ast.For, ast.AsyncFor, ast.While)
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


@dataclass(frozen=True)
class Shape:
    wrapped: str
    call_sites: int
    post_effects: tuple  # (hook verb, line offset inside the decorator), after the wrapped call only


def _parents(root):
    result = {}
    for node in ast.walk(root):
        for child in ast.iter_child_nodes(node):
            result[child] = node
    return result


def _terminal(call, parents):
    node = parents.get(call)
    while isinstance(node, (ast.Await, ast.Starred)):
        node = parents.get(node)
    return isinstance(node, ast.Return)


def _nearest_def(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, DEFS):
            return node
    return None


def _wrapped_name(outer, inner_name):
    names = set()
    for node in ast.walk(outer):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == inner_name:
            for decorator in node.decorator_list:
                if (isinstance(decorator, ast.Call) and len(decorator.args) == 1
                        and isinstance(decorator.args[0], ast.Name)
                        and ast.unparse(decorator.func).rsplit(".", 1)[-1] == "wraps"):
                    names.add(decorator.args[0].id)
    return names


def _local_collections(outer):
    """Names that only ever hold a set or dict made inside the decorator; `.update` on one is no ORM write."""
    made, other = set(), {item.arg for item in ast.walk(outer) if isinstance(item, ast.arg)}
    for node in ast.walk(outer):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            split = isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple) and (
                len(target.elts) == len(node.value.elts))
            for name, value in zip(target.elts, node.value.elts) if split else ((target, node.value),):
                if isinstance(name, ast.Name):
                    literal = isinstance(value, (ast.Dict, ast.Set)) or (
                        isinstance(value, ast.Call) and ast.unparse(value.func) in {"set", "dict"})
                    (made if literal else other).add(name.id)
    stores = [node.id for node in ast.walk(outer) if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)]
    return {name for name in made - other if stores.count(name) == 1}


def derive(outer, inner_name):
    """Return a Shape, or a str naming the construct that keeps this decorator outside the reviewed shape."""
    names = _wrapped_name(outer, inner_name)
    if len(names) != 1:
        return f"{inner_name} does not declare exactly one wrapped function through @wraps(...)"
    (name,) = names
    parents = _parents(outer)
    sites = [node for node in ast.walk(outer) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == name]
    if not sites:
        return f"{outer.name} never calls the function it wraps ({name})"
    groups = {}
    for site in sites:
        groups.setdefault(_nearest_def(site, parents), []).append(site)
    for owner, group in groups.items():
        for site in group:
            cursor = site
            while cursor in parents and parents[cursor] is not owner:
                cursor = parents[cursor]
                if isinstance(cursor, LOOPS):
                    return f"{outer.name} calls {name} inside a loop"
        loose = [site for site in group if not _terminal(site, parents)]
        returns = [site for site in group if _terminal(site, parents)]
        if len(group) > 1 and (len(loose) > 1 or any(site.lineno > loose[0].lineno for site in returns if loose)):
            return f"{outer.name} may call {name} more than once on one path"
    last = max(site.lineno for site in sites)
    effects, local = [], _local_collections(outer)
    for node in ast.walk(outer):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            verb = node.func.attr
            if verb == "update" and isinstance(node.func.value, ast.Name) and node.func.value.id in local:
                continue
            if verb in WRITE_VERBS:
                return f"{outer.name} writes directly ({verb})"
            if verb in HOOK_VERBS:
                if node.lineno <= last:
                    return f"{outer.name} runs {verb} before the wrapped call"
                effects.append((verb, node.lineno - outer.lineno))
    return Shape(name, len(sites), tuple(sorted(effects)))
