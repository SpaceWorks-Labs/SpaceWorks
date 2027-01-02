"""The one check a view always makes, or None. A plain reader: what it cannot prove, it does not state.

A check counts only when it is a refusal with a literal answer (`gate_local_action(user, Action.X, ..)`,
`if not rbac.can(user, Action.X, ..): raise`, `manager=True`, `if not is_superadmin(..): raise`) on a line that every
request reaches. Anything inside a condition, a union, a loop or a `try`, or passed in as a parameter, gives no answer.
"""
import ast
import inspect
import re
import sys
import textwrap
from functools import lru_cache
from importlib import import_module

REFUSING = {"gate_local_action", "gate_local_space", "require_action", "require_space_wide"}
ROLE_WORDS = re.compile(r"\bAction\.[A-Z]{3}|manager=True|superadmin|is_superuser|staff_standing|deny_local", re.I)
SIGN_IN_WORDS = re.compile(r"is_authenticated|IsAuthenticated|contact_mode|uses_contact_path")
DEPTH = 4


@lru_cache(maxsize=None)
def _tree(thing):
    try:
        return ast.parse(textwrap.dedent(inspect.getsource(thing))).body[0]
    except (OSError, TypeError, SyntaxError, IndexError):
        return None


def _certain(node):
    """The calls inside one expression that run whatever the values are."""
    if isinstance(node, ast.IfExp):
        yield from _certain(node.test)
    elif isinstance(node, ast.BoolOp):
        yield from _certain(node.values[0])
    elif isinstance(node, (ast.BinOp, ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        return
    else:
        if isinstance(node, ast.Call):
            yield node
        for child in ast.iter_child_nodes(node):
            yield from _certain(child)


def _name(call):
    return ast.unparse(call.func).rsplit(".", 1)[-1]


def _literal_action(call):
    found = [ast.unparse(arg) for arg in call.args]
    return {text.rsplit(".", 1)[1] for text in found if re.fullmatch(r"(\w+\.)*Action\.[A-Z_]+", text)}


def _refusal(test):
    """What `if <test>: raise` asks for: only `not can(.., Action.X, ..)` and `not is_superadmin(..)` are read."""
    if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not) and isinstance(test.operand, ast.Call):
        if _name(test.operand) == "can":
            return _literal_action(test.operand)
        if _name(test.operand) in ("is_superadmin", "_is_superadmin"):
            return {"superadmin"}
    return set()


def _called(call, function, owner):
    if isinstance(call.func, ast.Name):
        return vars(sys.modules[function.__module__]).get(call.func.id)
    if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
        holder = owner if call.func.value.id == "self" else vars(sys.modules[function.__module__]).get(call.func.value.id)
        return getattr(holder, call.func.attr, None) if holder is owner or inspect.ismodule(holder) else None
    return None


def _follow(function, owner, depth=DEPTH):
    function = inspect.unwrap(function) if callable(function) else None
    node = _tree(function) if inspect.isfunction(function) and function.__module__.startswith("apps.") else None
    found = set()
    for item in node.body if isinstance(node, ast.FunctionDef) else ():
        if isinstance(item, ast.If):
            if all(isinstance(line, ast.Raise) for line in item.body[-1:]):
                found |= _refusal(item.test)
            calls = list(_certain(item.test))
        elif isinstance(item, (ast.Expr, ast.Assign, ast.AnnAssign, ast.Return, ast.With)):
            calls = list(_certain(item)) if not isinstance(item, ast.With) else []
        else:
            continue
        for call in calls:
            if _name(call) in REFUSING:
                found |= _literal_action(call)
            elif any(k.arg == "manager" and ast.unparse(k.value) == "True" for k in call.keywords):
                found.add("Space Manager")
            elif depth:
                found |= _follow(_called(call, function, owner), owner, depth - 1)
        if any(isinstance(part, ast.Return) for part in ast.walk(item)):
            break  # some requests are answered here, so what follows is not for everyone
    return found


def _methods(view):
    names = ("get", "post", "put", "patch", "delete") if inspect.isclass(view) else ()
    return [getattr(view, name) for name in names if hasattr(view, name)]


@lru_cache(maxsize=None)
def always(view):
    """The one check every method of the view always makes, or None."""
    every = {frozenset(_follow(method, view)) for method in _methods(view)}
    only = next(iter(every)) if len(every) == 1 else ()
    return next(iter(only)) if len(only) == 1 else None


@lru_cache(maxsize=None)
def words(view):
    """The source of the view, its own base classes and everything of ours they name, two steps out."""
    seen, level = {}, [base for base in view.__mro__ if base.__module__.startswith("apps.")] if inspect.isclass(view) else [view]
    for _ in range(3):
        later = []
        for thing in level:
            node = _tree(thing)
            if thing in seen or node is None:
                continue
            seen[thing] = ast.unparse(node)
            space = dict(vars(sys.modules[thing.__module__]))
            for part in ast.walk(node):
                if isinstance(part, ast.ImportFrom):
                    source = import_module("." * part.level + (part.module or ""), sys.modules[thing.__module__].__package__)
                    space |= {name.asname or name.name: getattr(source, name.name, None) for name in part.names}
            for part in ast.walk(node):
                used = space.get(part.id) if isinstance(part, ast.Name) else None
                if isinstance(part, ast.Attribute) and isinstance(part.value, ast.Name):
                    holder = space.get(part.value.id)
                    used = getattr(holder, part.attr, None) if inspect.ismodule(holder) else None
                if (inspect.isfunction(used) or inspect.isclass(used)) and used.__module__.startswith("apps."):
                    later.append(used)
        level = later
    return "\n".join(seen.values())


def names_a_role(view):
    return bool(ROLE_WORDS.search(words(view)))


def asks_for_sign_in(view):
    return bool(SIGN_IN_WORDS.search(words(view)))


def named_actions(view):
    return set(re.findall(r"\bAction\.([A-Z][A-Z_]+)", words(view)))
