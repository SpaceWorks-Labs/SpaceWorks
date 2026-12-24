"""What a view method checks before it does anything else, followed through the helpers it calls.

Only statements that always run count: a check inside an `if` belongs to some requests, not to the route.
"""
import ast
import inspect
import re
import sys
import textwrap
from functools import lru_cache
from importlib import import_module
from importlib.util import resolve_name

from apps.accounts.rbac import Action

ACTIONS = {name for name in dir(Action) if name.isupper()}
GATES = re.compile(r"^(gate_|require_|scope_by_action$|get_scoped)")
SUPERADMIN = re.compile(r"superadmin|is_superuser", re.I)
NO_ACCOUNT_NEEDED = {"uses_contact_path", "contact_mode"}
DEPTH = 5


@lru_cache(maxsize=None)
def _tree(function):
    try:
        return ast.parse(textwrap.dedent(inspect.getsource(function))).body[0]
    except (OSError, TypeError, SyntaxError, IndexError):
        return None


def _always(statements):
    """Statements that run on every call; an `if` gives its test and, when it refuses, itself."""
    for item in statements:
        if isinstance(item, (ast.With, ast.Try)):
            yield from item.items if isinstance(item, ast.With) else ()
            yield from _always(item.body)
        elif isinstance(item, ast.If):
            yield item
            if any(isinstance(part, ast.Return) for line in item.body for part in ast.walk(line)):
                return  # some callers are already answered, so what follows is not for everyone
        elif not isinstance(item, (ast.For, ast.While, ast.FunctionDef, ast.ClassDef, ast.ImportFrom, ast.Import)):
            yield item


def _only_superadmin(test):
    """The condition is true for everyone except a superadmin."""
    if isinstance(test, ast.BoolOp) and isinstance(test.op, ast.Or):
        return any(map(_only_superadmin, test.values))
    if not (isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not)):
        return False
    inner = test.operand
    parts = inner.values if isinstance(inner, ast.BoolOp) and isinstance(inner.op, ast.Or) else [inner]
    return all(map(_names_superadmin, parts))


def _names_superadmin(part):
    """`is_superadmin(user)`, `user.is_superuser` or `user.role == Role.SUPERADMIN`; not a call that merely takes one."""
    if isinstance(part, ast.Compare):
        return any(ast.unparse(side).endswith(".SUPERADMIN") for side in part.comparators)
    named = part.func if isinstance(part, ast.Call) else part
    return isinstance(named, (ast.Name, ast.Attribute)) and bool(SUPERADMIN.search(ast.unparse(named).rsplit(".", 1)[-1]))


def _names(function, node):
    space = dict(vars(sys.modules[function.__module__]))
    for item in ast.walk(node):
        if isinstance(item, ast.ImportFrom):
            package = sys.modules[function.__module__].__package__
            module = import_module(resolve_name("." * item.level + (item.module or ""), package))
            for name in item.names:
                space[name.asname or name.name] = getattr(module, name.name, None)
    return space


def _called(call, space, owner):
    target = call.func
    if isinstance(target, ast.Name):
        return space.get(target.id)
    if isinstance(target, ast.Attribute):
        if isinstance(target.value, ast.Name):
            holder = owner if target.value.id in ("self", "cls") else space.get(target.value.id)
            return getattr(holder, target.attr, None) if inspect.ismodule(holder) or holder is owner else None
        if ast.unparse(target.value) == "super()":
            return next((vars(base)[target.attr] for base in owner.__mro__[1:] if target.attr in vars(base)), None)
    return None


def _follow(function, owner, depth, found, seen):
    function = inspect.unwrap(function) if callable(function) else function
    if not inspect.isfunction(function) or function in seen or not function.__module__.startswith("apps."):
        return
    seen.add(function)
    node = _tree(function)
    if not isinstance(node, ast.FunctionDef):
        return
    space = _names(function, node)
    for item in _always(node.body):
        refuses = isinstance(item, ast.If) and any(isinstance(line, ast.Raise) for line in item.body)
        if refuses and _only_superadmin(item.test):
            found.add("superadmin")
        for call in ast.walk(item.test if isinstance(item, ast.If) else item):
            if not isinstance(call, ast.Call):
                continue
            name = ast.unparse(call.func).rsplit(".", 1)[-1]
            if any(k.arg == "manager" and ast.unparse(k.value) == "True" for k in call.keywords):
                found.add("Space Manager")
            if name in NO_ACCOUNT_NEEDED:
                found.add("account-less")
            if GATES.match(name) or refuses and name == "can":
                found |= {part.attr for arg in call.args for part in ast.walk(arg)
                          if isinstance(part, ast.Attribute) and part.attr in ACTIONS
                          and ast.unparse(part.value).endswith("Action")}
            if depth:
                _follow(_called(call, space, owner), owner, depth - 1, found, seen)


@lru_cache(maxsize=None)
def guards(view):
    """{HTTP method: what it always checks}: "superadmin", "Space Manager", "account-less" or action names."""
    if not inspect.isclass(view):
        return {}
    result = {}
    for method in ("get", "post", "put", "patch", "delete"):
        if hasattr(view, method):
            found, seen = set(), set()
            for name in ("initial", "check_permissions", "throttle_signed_in_contacts", method):
                handler = inspect.getattr_static(view, name, None)
                _follow(getattr(handler, "func", handler), view, DEPTH, found, seen)
            result[method] = found
    return result
