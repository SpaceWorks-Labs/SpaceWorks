"""Generic structural-recursion proof for pure tree walkers (D09 plan compiler); pure AST, no Django import.

`prove(function)` re-reads the helper's CURRENT source and admits its recursion only when ALL hold:

* effect-free: every call is a pure builtin, an exception constructor, a pure stdlib module function, a
  safe read/format method on a plain name, a table-of-lambdas lookup, or a same-module (or SHARED_HELPERS) helper
  that is itself effect-free and does not call back (depth <= 3); no ORM verb, no global/nonlocal, no attribute receiver chain;
* shrinking: some parameter position p is passed, by EVERY recursive call, a value structurally derived from
  parameter p of that invocation (a subscript / `.get` / `.values()` / `.items()` of it, a loop variable over
  such a value, or a local assigned once from one), and p is never rebound. A finite (JSON) tree has no
  infinite descending chain, so the recursion terminates.

It raises `Refused` with the first violated rule; the caller turns that into "not proven" (never a pass).
"""
import ast
import builtins
import inspect
import textwrap

PURE_BUILTINS = frozenset({"isinstance", "len", "set", "next", "iter", "str", "type", "any", "all", "enumerate", "range",
                           "sorted", "list", "dict", "tuple", "bool", "int", "float", "min", "max", "abs", "reversed",
                           "zip", "frozenset", "repr", "sum"})
PURE_MODULES = frozenset({"uuid", "math", "re", "unicodedata", "json"})
SAFE_METHODS = frozenset({"get", "values", "items", "keys", "append", "extend", "search", "match", "fullmatch", "join",
                          "format", "startswith", "endswith", "lower", "upper", "strip", "split", "encode"})
# A helper of another module may be called when this same proof holds for its current source too.
SHARED_HELPERS = frozenset({("apps.devices.input_safety", "storable_text")})
WRITE_VERBS = frozenset({"save", "create", "delete", "update", "bulk_create", "bulk_update", "get_or_create",
                         "update_or_create", "execute", "executemany", "raw"})
DERIVE_METHODS = frozenset({"get", "values", "items", "keys"})
DERIVE_FUNCTIONS = frozenset({"enumerate", "list", "sorted", "reversed", "tuple", "iter"})
HELPER_DEPTH = 3


class Refused(Exception):
    pass


def need(condition, message):
    if not condition:
        raise Refused(message)


def parse(function):
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(function)))
    except (OSError, TypeError, SyntaxError) as error:
        raise Refused(f"{function!r}: inspectable source required") from error
    node = next((item for item in tree.body if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))), None)
    need(node is not None, f"{function!r}: one function definition required")
    return node


def lookup(function, name):
    scope = getattr(function, "__globals__", {})
    return scope[name] if name in scope else getattr(builtins, name, None)


def is_exception(value):
    return inspect.isclass(value) and issubclass(value, BaseException)


def pure_lambda_table(value):
    return isinstance(value, dict) and bool(value) and all(
        inspect.isfunction(item) and item.__name__ == "<lambda>"
        and set(item.__code__.co_names) <= PURE_BUILTINS | {"dict", "list"} for item in value.values())


def check_call(call, function, name, seen, depth):
    func = call.func
    if isinstance(func, ast.Name):
        if func.id == name and depth == 0:
            return
        target = lookup(function, func.id)
        if func.id in PURE_BUILTINS and target is getattr(builtins, func.id, None):
            return
        if is_exception(target) or func.id in {"gettext", "_"} and getattr(target, "__module__", "").startswith(
                "django.utils.translation"):
            return
        need(inspect.isfunction(target) and (target.__module__ == function.__module__
                                             or (target.__module__, target.__name__) in SHARED_HELPERS)
             and depth < HELPER_DEPTH and target not in seen, f"{name}: call {func.id} is not a reviewed pure helper")
        prove_pure(target, (*seen, function), depth + 1)
    elif isinstance(func, ast.Attribute):
        need(func.attr not in WRITE_VERBS, f"{name}: persistence verb {func.attr}")
        owner = func.value
        if isinstance(owner, ast.Constant):
            need(func.attr in SAFE_METHODS, f"{name}: method {func.attr} on a constant")
            return
        need(isinstance(owner, ast.Name), f"{name}: call on a receiver chain {ast.unparse(func)}")
        value = lookup(function, owner.id)
        if inspect.ismodule(value):
            member = getattr(value, func.attr, None)
            need(value.__name__.split(".")[0] in PURE_MODULES or is_exception(member),
                 f"{name}: module call {ast.unparse(func)} is not reviewed")
            return
        need(not inspect.isclass(value) and func.attr in SAFE_METHODS, f"{name}: method call {ast.unparse(func)}")
    elif isinstance(func, ast.Subscript) and isinstance(func.value, ast.Name):
        need(pure_lambda_table(lookup(function, func.value.id)), f"{name}: dispatch table {func.value.id} is not pure")
    else:
        raise Refused(f"{name}: unreviewed call form {ast.unparse(func)}")


def prove_pure(function, seen, depth):
    node = parse(function)
    # A plain `yield value` only hands results out; a yield whose own value is used takes state in from outside.
    given = {id(item.value) for item in ast.walk(node) if isinstance(item, ast.Expr)}
    for item in ast.walk(node):
        need(not isinstance(item, (ast.Global, ast.Nonlocal, ast.Await))
             and (not isinstance(item, (ast.Yield, ast.YieldFrom)) or id(item) in given),
             f"{node.name}: global/async/generator state")
        if isinstance(item, ast.Call):
            check_call(item, function, node.name, seen, depth)


def derived(expr, names):
    if isinstance(expr, ast.Name):
        return expr.id in names
    if isinstance(expr, ast.Subscript):
        return derived(expr.value, names)
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Attribute) and expr.func.attr in DERIVE_METHODS:
        return derived(expr.func.value, names)
    if isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name) and expr.func.id in DERIVE_FUNCTIONS and expr.args:
        return derived(expr.args[0], names)
    return False


def bindings(node):
    """name -> list of (kind, source expression or None) for every Store of that name in the function body."""
    found = {}

    def store(target, kind, source):
        for part in ast.walk(target):
            if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
                found.setdefault(part.id, []).append((kind, source if isinstance(target, ast.Name) or kind == "loop" else None))

    for item in ast.walk(node):
        if isinstance(item, ast.Assign):
            for target in item.targets:
                store(target, "assign", item.value)
        elif isinstance(item, (ast.AugAssign, ast.AnnAssign, ast.NamedExpr)):
            store(item.target, "other", None)
        elif isinstance(item, (ast.For, ast.AsyncFor)):
            store(item.target, "loop", item.iter)
        elif isinstance(item, ast.comprehension):
            store(item.target, "loop", item.iter)
        elif isinstance(item, (ast.With, ast.AsyncWith)):
            for entry in item.items:
                if entry.optional_vars is not None:
                    store(entry.optional_vars, "other", None)
        elif isinstance(item, ast.ExceptHandler) and item.name:
            found.setdefault(item.name, []).append(("other", None))
    return found


def derived_names(node, measure):
    stores, names = bindings(node), {measure}
    need(measure not in stores, f"{node.name}: recursion measure {measure} is rebound")
    changed = True
    while changed:
        changed = False
        for name, entries in stores.items():
            if name not in names and all(kind in {"assign", "loop"} and source is not None and derived(source, names)
                                         for kind, source in entries):
                names.add(name)
                changed = True
    return names


def prove(function):
    """None when the recursion is effect-free and structurally shrinking; raises Refused otherwise."""
    node = parse(function)
    prove_pure(function, (), 0)
    calls = [item for item in ast.walk(node) if isinstance(item, ast.Call)
             and isinstance(item.func, ast.Name) and item.func.id == node.name]
    need(calls, f"{node.name}: no recursive call")
    parameters = [item.arg for item in node.args.args]
    reasons = []
    for position, measure in enumerate(parameters):
        try:
            names = derived_names(node, measure)
        except Refused as error:
            reasons.append(str(error))
            continue
        arguments = [call.args[position] if position < len(call.args) else
                     next((word.value for word in call.keywords if word.arg == measure), None) for call in calls]
        if all(item is not None and derived(item, names) and not (isinstance(item, ast.Name) and item.id == measure)
               for item in arguments):
            return None
        reasons.append(f"{node.name}: {measure} does not strictly shrink in every recursive call")
    raise Refused("; ".join(reasons) or f"{node.name}: no parameter")
