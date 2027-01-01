"""Which session checks a view method can reach, read from its source.

For `docs/mobile/MOBILE-API-0.12.0.md` and `test_writes_ask_like_reads.py`: does a route refuse a phone with
`full_session_required`, does it refuse tokens and app connections only (`OWN`), and does it ask for a recent proof
(`recent_reauth_required`)? The walk starts at the view's handler, `initial`, `dispatch` and
its permission classes, follows calls into `apps.*`, and keeps whether a check is reached ``always`` or only ``sometimes``
(inside an `if`, a loop, an `except`, behind `and`/`or`, or as a function handed on). An `if request.method ...` is decided
for the method of the operation; a check whose refusal is caught only asks, so it does not count.
"""
import ast
import functools
import importlib
import inspect
import textwrap

from apps.accounts import reauthentication
from apps.payments import payout_session
from apps.payments.event_payouts import authority

FULL, STEP, OWN = "full_session", "step_up", "own_session"
ALWAYS, SOMETIMES = "always", "sometimes"
CHECKS = {payout_session.require_full_session: {FULL: ALWAYS}, authority.require_payout_session: {FULL: ALWAYS},
          reauthentication.require_recent_reauth: {STEP: ALWAYS},
          payout_session.require_own_payout_session: {OWN: ALWAYS},
          payout_session.full_session: {FULL: SOMETIMES}}  # asks without refusing: amounts are left out
#: `require(full_session(request), ...)` refuses, like the function that does both.
REFUSING = {"full_session": payout_session.require_full_session,
            "own_payout_session": payout_session.require_own_payout_session}
#: Asks only to choose which refusal comes first; the view itself decides who gets in.
NOT_A_CHECK = {("apps.events.judging.api_common", "initial"): payout_session.full_session}
REFUSALS = {"PermissionDenied", "APIException", "RecentAuthenticationRequired", "Exception"}
DEPTH = 7


def _merge(found, more, *, sometimes=False):
    for check, how in more.items():
        if found.get(check) != ALWAYS:
            found[check] = SOMETIMES if sometimes else how


@functools.lru_cache(None)
def _tree(func):
    try:
        node = ast.parse(textwrap.dedent(inspect.getsource(func))).body[0]
    except (OSError, TypeError, SyntaxError, IndexError):
        return None
    return node if isinstance(node, ast.FunctionDef) else None


def _by_method(test, method):
    """True or False for `request.method == "GET"`, `!=`, `in {...}` and `not in {...}`; None for any other test."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.left, ast.Attribute)
            and test.left.attr == "method"):
        return None
    try:
        values = ast.literal_eval(test.comparators[0])
    except ValueError:
        return None
    named = method in ({values} if isinstance(values, str) else set(values))
    return {ast.Eq: named, ast.In: named, ast.NotEq: not named, ast.NotIn: not named}.get(type(test.ops[0]))


def _catches_refusal(node):
    return any(handler.type is not None and not any(isinstance(part, ast.Raise) for part in ast.walk(handler))
               and REFUSALS & {getattr(part, "id", getattr(part, "attr", None)) for part in ast.walk(handler.type)}
               for handler in node.handlers)


def _refuses_without(node):
    """The sessions that `require(<session> and ..., "full_session_required")` insists on."""
    if getattr(node.func, "id", None) != "require" or not node.args:
        return []
    parts = node.args[0].values if isinstance(node.args[0], ast.BoolOp) and isinstance(node.args[0].op, ast.And) else node.args[:1]
    names = [getattr(part.func, "id", None) for part in parts if isinstance(part, ast.Call)]
    return [REFUSING[name] for name in names if name in REFUSING]


def _calls(node, sometimes, out, method):
    """(expression of the called or handed-on function, sometimes) for everything below ``node``."""
    later = ()
    if isinstance(node, ast.If) and _by_method(node.test, method) is not None:
        for child in node.body if _by_method(node.test, method) else node.orelse:
            _calls(child, sometimes, out, method)
        return
    if isinstance(node, ast.Try) and _catches_refusal(node):
        later = (*node.orelse, *node.finalbody)
    elif isinstance(node, (ast.If, ast.IfExp)):
        _calls(node.test, sometimes, out, method)
        parts = (node.body, node.orelse) if isinstance(node, ast.IfExp) else node.body + node.orelse
        later = tuple(parts)
    elif isinstance(node, ast.BoolOp):
        _calls(node.values[0], sometimes, out, method)
        later = node.values[1:]
    elif isinstance(node, (ast.For, ast.While, ast.ExceptHandler, ast.FunctionDef, ast.Lambda)):
        later = tuple(ast.iter_child_nodes(node))
    else:
        if isinstance(node, ast.Call):
            out.append((node.func, sometimes))
            out.extend((check, sometimes) for check in _refuses_without(node))
            handed_on = [*node.args, *(keyword.value for keyword in node.keywords)]
            out.extend((value, True) for value in handed_on if isinstance(value, (ast.Name, ast.Attribute)))
        for child in ast.iter_child_nodes(node):
            _calls(child, sometimes, out, method)
        return
    for child in later:
        _calls(child, True, out, method)


def _scope(func, tree):
    """The names the function sees, its own late imports included."""
    scope, package = dict(func.__globals__), func.__globals__.get("__package__") or ""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        source = "." * node.level + (node.module or "")
        for alias in node.names:
            try:
                module = importlib.import_module(source, package)
                value = getattr(module, alias.name, None) or importlib.import_module(f"{module.__name__}.{alias.name}")
            except ImportError:
                continue
            scope[alias.asname or alias.name] = value
    return scope


def _inherited(func, owner, name):
    """What `super().name` is inside ``func`` for an object of class ``owner``."""
    line = getattr(owner, "__mro__", ())
    own = next((index for index, base in enumerate(line)
                if inspect.unwrap(vars(base).get(func.__name__) or _inherited) is func), None)
    return next((vars(base)[name] for base in line[own + 1:] if name in vars(base)), None) if own is not None else None


def _named(node, scope, owner, func=None):
    if inspect.isfunction(node):
        return node
    if isinstance(node, ast.Name):
        return scope.get(node.id)
    if not isinstance(node, ast.Attribute):
        return None
    if isinstance(node.value, ast.Call) and getattr(node.value.func, "id", None) == "super":
        return _inherited(func, owner, node.attr)
    if isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
        return getattr(owner, node.attr, None)
    base = _named(node.value, scope, owner)
    return getattr(base, node.attr, None) if inspect.ismodule(base) or inspect.isclass(base) else None


@functools.lru_cache(None)
def _plan(func, method):
    """(calls, scope, uses its own class) of a function, or None when its source cannot be read."""
    tree = _tree(func)
    if tree is None:
        return None
    out, may_have_left = [], False
    for part in tree.body:
        _calls(part, may_have_left, out, method)
        if isinstance(part, ast.If) and _by_method(part.test, method) is None:
            may_have_left = may_have_left or any(isinstance(step, ast.Return) for step in part.body)
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    return out, _scope(func, tree), bool(names & {"self", "cls", "super"})


_known = {}


def reached(func, owner, method, depth=DEPTH):
    """{check: always|sometimes} from ``func`` on. ``owner`` is the class that ``self`` stands for."""
    func = inspect.unwrap(getattr(func, "__func__", func)) if callable(func) else func
    func = getattr(func, "__func__", func)
    if not inspect.isfunction(func):
        return {}
    if func in CHECKS:
        return CHECKS[func]
    if depth == 0 or not (func.__module__ or "").startswith("apps."):
        return {}
    plan = _plan(func, method)
    if plan is None:
        return {}
    calls, scope, own_class = plan
    key = (func, owner if own_class else None, method, depth)
    if key not in _known:
        _known[key] = {}  # a function that calls itself adds nothing new
        found = {}
        for expression, sometimes in calls:
            target = _named(expression, scope, owner, func)
            if target is not None and NOT_A_CHECK.get((func.__module__, func.__name__)) is target:
                continue
            if inspect.isclass(target) and target.__module__.startswith("apps."):
                _merge(found, reached(target.__init__, target, method, depth - 1), sometimes=sometimes)
            elif callable(target) and not inspect.isclass(target):
                _merge(found, reached(target, owner, method, depth - 1), sometimes=sometimes)
        _known[key] = found
    return _known[key]


def view_checks(view, handler, method):
    """The checks of one operation."""
    found = {}
    for name in ("initial", "dispatch", "check_permissions", handler):
        _merge(found, reached(getattr(view, name, None), view, method))
    for permission in getattr(view, "permission_classes", ()):
        _merge(found, reached(getattr(permission, "has_permission", None), permission, method))
    return found
