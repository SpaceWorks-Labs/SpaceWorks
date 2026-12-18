"""Source-only classifier for D03 execute() sites whose SQL text is not a literal.

Every site is classified FROM ITS CURRENT SOURCE, never by path or name:

* ``no_sql_argument``       - ``pipe.execute()`` style call with no SQL text at all (Redis pipelines).
* ``constant_template``     - every piece of the text is a literal, a module constant or a
                              module/function binding of those (nothing caller-controlled).
* ``allow_listed_identifiers`` - the text interpolates only quoted identifiers (``quote_name``,
                              ``q``/``quote`` helpers), Django metadata (``db_table``, ``column``),
                              constants, literal tuples or placeholders; values travel as parameters.
* ``psycopg_composed``      - ``sql.SQL(<trusted template>).format(...)``: psycopg refuses any
                              non-Composable ``format`` argument, so identifiers are quoted by the library.
* ``wrapper_passthrough``   - a Django ``execute_wrapper`` forwarding ``(sql, params, many, context)``
                              unchanged: the text was built (and classified) at the original call site.
* ``non_sql_callable``      - a bare/``self`` ``execute(...)`` that is a domain command, not a cursor.
* ``unreviewed``            - anything else (a parameter, helper result or unknown binding reaches
                              the text). Those sites need a reviewed row in ``dynamic_sql_reviews``.

A concurrency certificate is a separate question (``proof_census_D03``); this module only answers
"can untrusted text reach the statement?". It never certifies a lock, never executes anything.
"""
import ast

QUOTERS = {"q", "quote", "_quote", "quote_name", "quote_ident", "quote_identifier"}
METADATA_ATTRS = {"db_table", "column", "attname"}
NEUTRAL_METHODS = {"rstrip", "strip", "lower", "upper", "join", "format", "replace", "items", "values", "keys"}


def _is_constant_assignment(value):
    return isinstance(value, (ast.Constant, ast.JoinedStr, ast.BinOp, ast.Tuple, ast.List, ast.Dict, ast.Call))


class Context:
    def __init__(self, site, tree, owner=None, path=None):
        self.site, self.tree = site, tree
        self.path = path or site.path
        owner = owner if owner is not None else site.owner
        self.owner = owner if isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)) else None
        self.module = self._module_bindings()
        self.local = self._local_bindings()
        self.params = self._params()

    def _module_bindings(self):
        result = {}
        for node in self.tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        result.setdefault(target.id, []).append(node.value)
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
                result.setdefault(node.target.id, []).append(node.value)
        return result

    def _local_bindings(self):
        result = {}
        if self.owner is None:
            return result
        for node in ast.walk(self.owner):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    for name in ast.walk(target):
                        if isinstance(name, ast.Name):
                            result.setdefault(name.id, []).append(node.value if isinstance(target, ast.Name)
                                                                  else ("unpack", node.value))
            elif isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                result.setdefault(node.target.id, []).append(("aug", node.value))
            elif isinstance(node, (ast.For, ast.AsyncFor)):
                for name in ast.walk(node.target):
                    if isinstance(name, ast.Name):
                        result.setdefault(name.id, []).append(("iter", node.iter))
        return result

    def _params(self):
        if self.owner is None:
            return set()
        args = self.owner.args
        return {a.arg for a in [*args.posonlyargs, *args.args, *args.kwonlyargs,
                                *([args.vararg] if args.vararg else []), *([args.kwarg] if args.kwarg else [])]}


def trusted(expr, ctx, seen=(), comp=frozenset()):
    """True only when no caller-controlled text can reach this expression."""
    if len(seen) > 14:
        return False
    if isinstance(expr, ast.Constant):
        return True
    if isinstance(expr, ast.JoinedStr):
        return all(trusted(v, ctx, seen, comp) for v in expr.values)
    if isinstance(expr, ast.FormattedValue):
        return trusted(expr.value, ctx, seen, comp)
    if isinstance(expr, ast.Name):
        return _name_trusted(expr.id, ctx, seen, comp)
    if isinstance(expr, ast.Attribute):
        return expr.attr in METADATA_ATTRS or trusted(expr.value, ctx, seen, comp)
    if isinstance(expr, ast.BinOp):
        if isinstance(expr.op, ast.Mult):
            return trusted(expr.left, ctx, seen, comp)
        return trusted(expr.left, ctx, seen, comp) and trusted(expr.right, ctx, seen, comp)
    if isinstance(expr, ast.IfExp):
        return trusted(expr.body, ctx, seen, comp) and trusted(expr.orelse, ctx, seen, comp)
    if isinstance(expr, ast.Subscript):
        return trusted(expr.value, ctx, seen, comp)
    if isinstance(expr, (ast.List, ast.Tuple, ast.Set)):
        return all(trusted(e, ctx, seen, comp) for e in expr.elts)
    if isinstance(expr, ast.Dict):
        return all(trusted(v, ctx, seen, comp) for v in expr.values)
    if isinstance(expr, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
        # A loop variable is trusted only when what it iterates is; otherwise the element must be a
        # literal or a quoted identifier on its own.
        bound = set(comp)
        for gen in expr.generators:
            if trusted(gen.iter, ctx, seen, comp):
                bound |= {n.id for n in ast.walk(gen.target) if isinstance(n, ast.Name)}
        return trusted(expr.elt, ctx, seen, frozenset(bound))
    if isinstance(expr, ast.Call):
        return _call_trusted(expr, ctx, seen, comp)
    return False


def _name_trusted(name, ctx, seen, comp):
    if name in comp:
        return True
    if name in seen:
        return True  # a self-referential accumulation adds nothing new; other pieces decide
    seen = (*seen, name)
    if name in ctx.local:
        for value in ctx.local[name]:
            if isinstance(value, tuple):
                kind, value = value
                if kind == "aug" and not trusted(value, ctx, seen, comp):
                    return False
                if kind in {"iter", "unpack"} and not trusted(value, ctx, seen, comp):
                    return False
            elif not trusted(value, ctx, seen, comp):
                return False
        return name not in ctx.params or _callers_trusted(name, ctx, seen)
    if name in ctx.params:
        return _callers_trusted(name, ctx, seen)
    if name in ctx.module:
        return all(trusted(v, ctx, seen, comp) for v in ctx.module[name])
    if _imported_constant(name, ctx, seen):
        return True
    return name in {"None", "True", "False"}


def _call_trusted(call, ctx, seen, comp):
    func = call.func
    name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
    if isinstance(func, ast.Attribute) and ast.unparse(func).endswith("ops.quote_name"):
        return True
    if isinstance(func, ast.Name) and name in QUOTERS:
        return _quoter_is_real(name, ctx)
    if isinstance(func, ast.Attribute) and ast.unparse(func) in {"sql.Identifier"}:
        return True
    if name in {"str", "len", "tuple", "sorted", "list"}:
        return all(trusted(a, ctx, seen, comp) for a in call.args)
    if isinstance(func, ast.Attribute) and name in NEUTRAL_METHODS:
        return trusted(func.value, ctx, seen, comp) and all(trusted(a, ctx, seen, comp) for a in call.args)
    if isinstance(func, ast.Attribute) and ast.unparse(func) == "sql.SQL":
        return all(trusted(a, ctx, seen, comp) for a in call.args)
    return False


def _composed(expr):
    """sql.SQL(<template>).format(...) / sql.SQL(...).join(...) chains."""
    node = expr
    while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"format", "join"}:
        node = node.func.value
    return isinstance(node, ast.Call) and ast.unparse(node.func) == "sql.SQL", node


def classify(site, tree):
    """Return (category, parameterised) for one execute/executemany site."""
    ctx = Context(site, tree)
    arg = site.node.args[0] if site.node.args else None
    parameterised = len(site.node.args) > 1 or any(k.arg == "params" for k in site.node.keywords)
    if arg is None:
        return "no_sql_argument", False
    if site.receiver in {"", "self"}:
        if _forwards_wrapper(site):
            return "wrapper_passthrough", parameterised
        if not isinstance(arg, (ast.Constant, ast.JoinedStr, ast.BinOp)):
            return "non_sql_callable", parameterised
    composed, root = _composed(arg)
    if composed:
        return ("psycopg_composed" if all(trusted(a, ctx) for a in root.args) else "unreviewed"), parameterised
    if not trusted(arg, ctx):
        return "unreviewed", parameterised
    if isinstance(arg, ast.Constant) or (isinstance(arg, ast.Name) and arg.id in ctx.module):
        return "constant_template", parameterised
    return "allow_listed_identifiers", parameterised


def _forwards_wrapper(site):
    """execute(sql, params, many, context) inside a function whose params are (execute, sql, params, many, context)."""
    owner = site.owner
    if not isinstance(owner, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    names = [a.arg for a in owner.args.args]
    if names[-5:] != ["execute", "sql", "params", "many", "context"] or len(site.node.args) != 4:
        return False
    return [getattr(a, "id", None) for a in site.node.args] == ["sql", "params", "many", "context"]


def _escapes(function):
    body = ast.unparse(function)
    return "quote_name" in body or ".replace('\"', '\"\"')" in body or "replace('\"', '\"\"')" in body


def _quoter_is_real(name, ctx):
    """A quoting helper counts only when its binding is traced to a real escaper."""
    for value in ctx.local.get(name, ()):
        if isinstance(value, ast.AST) and ast.unparse(value).endswith("ops.quote_name"):
            return all(isinstance(v, ast.AST) and ast.unparse(v).endswith("ops.quote_name") for v in ctx.local[name])
    if name in ctx.local or name in ctx.params:
        return False
    for node in ctx.tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return _escapes(node)
    from tests.census.adapters.d03_locks import imports, source_tree
    owner = ctx.owner if ctx.owner is not None else ctx.tree
    resolved = imports(ctx.path, ctx.tree, owner) if ctx.owner is not None else {}
    target = resolved.get(name)
    if target is None:
        return False
    module, _, original = target.rpartition(".")
    tree = source_tree(module.replace(".", "/") + ".py")
    if tree is None:
        return False
    return any(isinstance(n, ast.FunctionDef) and n.name == original and _escapes(n) for n in tree.body)


def _callers_trusted(name, ctx, seen):
    """A parameter is trusted only when EVERY call in this module passes trusted text for it.

    The helper must be private to the module (leading underscore or nested) so no unseen caller exists.
    """
    owner = ctx.owner
    if owner is None or len(seen) > 8 or not (owner.name.startswith("_") or owner is not ctx.site.owner):
        return False
    positions = [a.arg for a in owner.args.args if a.arg not in {"self", "cls"}]
    if name not in positions:
        return False
    index = positions.index(name)
    parents = {c: p for p in ast.walk(ctx.tree) for c in ast.iter_child_nodes(p)}
    found = 0
    for call in ast.walk(ctx.tree):
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        called = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
        if called != owner.name:
            continue
        found += 1
        keyword = next((k.value for k in call.keywords if k.arg == name), None)
        argument = keyword if keyword is not None else call.args[index] if index < len(call.args) else None
        if argument is None or any(isinstance(a, ast.Starred) for a in call.args):
            return False
        holder = call
        while holder in parents and not isinstance(holder, (ast.FunctionDef, ast.AsyncFunctionDef)):
            holder = parents[holder]
        caller = Context(ctx.site, ctx.tree, holder if isinstance(holder, (ast.FunctionDef, ast.AsyncFunctionDef)) else None)
        if not trusted(argument, caller, (*seen, ("call", owner.name))):
            return False
    return found > 0


def _imported_constant(name, ctx, seen):
    """A module-level ``NAME = <trusted expression>`` imported from another repo module."""
    from tests.census.adapters.d03_locks import imports, source_tree
    target = imports(ctx.path, ctx.tree, ctx.tree).get(name)
    if target is None or len(seen) > 8:
        return False
    module, _, original = target.rpartition(".")
    tree = source_tree(module.replace(".", "/") + ".py")
    if tree is None:
        return False
    other = Context(ctx.site, tree, None, module.replace(".", "/") + ".py")
    values = other.module.get(original)
    return bool(values) and all(trusted(v, other, (*seen, ("import", name))) for v in values)
