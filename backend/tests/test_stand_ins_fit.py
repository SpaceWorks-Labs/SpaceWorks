"""A function put in place of an app function accepts every way the app calls it (no database).

``monkeypatch.setattr`` and ``mock.patch`` put a stand-in where the app looks a function up. When the real one
gains a parameter, the stand-in raises ``TypeError`` only at run time, often inside a sweep that swallows it.
This reads every such site in the tests and compares the stand-in's parameters with the app's own calls; where
no call can be read (a method), with the real function's required parameters. ``*args``/``**kwargs`` fit.
What cannot be read is counted as "not checked" and warned about, so nobody takes it for checked.
"""

import ast
import gc
import importlib
import inspect
import warnings
from collections import Counter
from functools import lru_cache
from pathlib import Path

from django.db.models import Manager, QuerySet

from tests.stand_in_reading import FUNCTIONS, ROOT, app_calls, chain, sites, sources

MOCKS = {"Mock", "MagicMock", "AsyncMock", "PropertyMock"}
MISSING = object()


_MODULES = {}


def load(name):
    """The module called ``name``, else None. Python does not remember a failed import, so this does - but only
    "there is no such module": another ImportError can be a cycle that succeeds on a later try."""
    if name in _MODULES:
        return _MODULES[name]
    parent = name.rpartition(".")[0]
    if parent and not hasattr(load(parent), "__path__"):
        return None
    try:
        module = importlib.import_module(name)
    except ModuleNotFoundError as error:
        if error.name != name:
            return None
        module = None
    except ImportError:
        return None
    _MODULES[name] = module
    return module


def resolve(dotted):
    parts = dotted.split(".")
    for size in range(len(parts), 0, -1):
        value = load(".".join(parts[:size]))
        if value is None:
            continue
        for part in parts[size:]:
            value = getattr(value, part, MISSING)
            if value is MISSING:
                return MISSING
        return value
    return MISSING


def text(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def target(call, names):
    """(dotted owner.attr, replacement node) of a patching call; (None, reason) if the place cannot be read."""
    func = chain(call.func) or (["?", call.func.attr] if isinstance(call.func, ast.Attribute) else ["?"])
    keywords = {k.arg: k.value for k in call.keywords}
    args = call.args
    if func[-1] == "setattr" and len(func) > 1:
        by_object = None
    elif func[-2:] == ["patch", "object"] or func == ["patch_object"]:
        by_object = True
    elif func[-1] == "patch" and len(func) <= 2:
        by_object = False
    else:
        return None
    if "autospec" in keywords or "spec" in keywords:
        return None
    if by_object is None:
        by_object = len(args) >= 2 and text(args[0]) is None
    if by_object:
        if len(args) < 2 or text(args[1]) is None:
            return None, "name is not written out"
        owner = chain(args[0])
        if not owner or owner[0] not in names:
            return None, "object is a variable"
        place, rest = ".".join([names[owner[0]], *owner[1:], text(args[1])]), args[2:]
    else:
        if not args or text(args[0]) is None:
            return None, "target is not written out"
        place, rest = text(args[0]), args[1:]
    replacement = rest[0] if rest else keywords.get("value", keywords.get("new", keywords.get("side_effect")))
    return (place, replacement) if replacement is not None else None


def stand_in(node, scopes):
    """(arguments, None) of a readable function; (None, reason) if unreadable; None if it accepts anything."""
    if isinstance(node, ast.Lambda):
        return node.args, None
    if isinstance(node, ast.Call):
        func = chain(node.func) or ["?"]
        if func[-1] in MOCKS:
            side = next((k.value for k in node.keywords if k.arg == "side_effect"), None)
            return stand_in(side, scopes) if isinstance(side, (ast.Lambda, ast.Name)) else None
        return None, "built by a call"
    if isinstance(node, ast.Name):
        for scope in reversed(scopes):
            own = bound_names(scope)
            if node.id in own:
                found = own[node.id]
                if isinstance(found, ast.FunctionDef) and not found.decorator_list:
                    return found.args, None
                return (None, "a variable") if found is None else (None, "a decorated function or a class")
        return None, "imported or a variable"
    if isinstance(node, ast.Constant) or isinstance(node, (ast.List, ast.Dict, ast.Tuple, ast.Set)):
        return None
    return None, "a value that cannot be read"


@lru_cache(maxsize=512)
def bound_names(node):
    """Functions and variables a scope binds itself (not those of nested functions)."""
    found = {}
    if isinstance(node, (*FUNCTIONS, ast.Lambda)):
        every = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
        found.update({a.arg: None for a in every})
    pending = list(node.body) if isinstance(node.body, list) else []
    while pending:
        child = pending.pop()
        if isinstance(child, (*FUNCTIONS, ast.ClassDef)):
            found[child.name] = child
            continue
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            found.setdefault(child.id, None)
        pending.extend(ast.iter_child_nodes(child))
    return found


def real_parameters(place):
    """(signature, bound) of the function that sits at ``place``; None when there is no function to fit."""
    owner_name, _, attr = place.rpartition(".")
    owner = resolve(owner_name)
    if owner is MISSING:
        return MISSING
    if inspect.isclass(owner):
        raw = inspect.getattr_static(owner, attr, MISSING)
        if raw is MISSING:
            return MISSING
        if isinstance(raw, (classmethod, property)):
            return MISSING
        value = raw.__func__ if isinstance(raw, staticmethod) else raw
    else:
        value = getattr(owner, attr, MISSING)
    if value is MISSING:
        return MISSING
    if not (inspect.isfunction(value) or inspect.ismethod(value) or inspect.isclass(value)):
        return None
    try:
        return inspect.signature(value)
    except (TypeError, ValueError):
        return MISSING


def minimal_call(signature):
    positional = [p for p in signature.parameters.values()
                  if p.default is p.empty and p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
    keywords = tuple(p.name for p in signature.parameters.values() if p.kind == p.KEYWORD_ONLY and p.default is p.empty)
    return len(positional), keywords, "its required parameters"


def over_the_signature(args, signature):
    """With no app call to read: can ``args`` take the required parameters, and is all it needs there?"""
    count, keywords, _ = minimal_call(signature)
    positional = [a.arg for a in args.posonlyargs + args.args]
    if not args.vararg and count > len(positional):
        return f"takes {len(positional)} positional, the real one requires {count}"
    unknown = [] if args.kwarg else [k for k in keywords if k not in {a.arg for a in args.args + args.kwonlyargs}]
    if unknown:
        return "does not accept " + ", ".join(unknown)
    real = signature.parameters
    if any(p.kind == p.VAR_KEYWORD for p in real.values()):
        return ""
    needed = positional[count:len(positional) - len(args.defaults)]
    needed += [a.arg for a, default in zip(args.kwonlyargs, args.kw_defaults) if default is None]
    anything = any(p.kind == p.VAR_POSITIONAL for p in real.values())
    extra = [name for name in needed if name not in real and not anything]
    return "requires " + ", ".join(extra) + " which the real one does not have" if extra else ""


def difference(args, count, keywords):
    """Why a stand-in with ``args`` cannot take ``count`` positional arguments plus ``keywords``; "" if it can."""
    positional = [a.arg for a in args.posonlyargs + args.args]
    by_name = {a.arg for a in args.args + args.kwonlyargs}
    if not args.vararg and count > len(positional):
        return f"takes {len(positional)} positional, is given {count}"
    unknown = [] if args.kwarg else [k for k in keywords if k not in by_name]
    if unknown:
        return "does not accept " + ", ".join(unknown)
    given = set(positional[:count]) | set(keywords)
    required = positional[:len(positional) - len(args.defaults)]
    required += [a.arg for a, default in zip(args.kwonlyargs, args.kw_defaults) if default is None]
    missing = [name for name in required if name not in given]
    return "requires " + ", ".join(missing) + " which is not given" if missing else ""


def by_owner(calls):
    """The app's calls keyed by (owner object, attribute), so every spelling of one place meets."""
    found = {}
    for key, shapes in calls.items():
        owner_name, _, attr = key.rpartition(".")
        owner = resolve(owner_name) if owner_name else MISSING
        if owner is not MISSING and not isinstance(owner, (Manager, QuerySet)):
            found.setdefault((id(owner), attr), (owner, set()))[1].update(shapes)
    return found


def calls_of(calls, place, owner):
    """The app's calls a patch of ``place`` reaches. Of a library reached through an app module, only its own."""
    parts = place.split(".")
    shapes = calls.get((id(owner), parts[-1]), (None, set()))[1]
    library = inspect.ismodule(owner) and not owner.__name__.startswith(("apps.", "config."))
    if library and parts[0] in ("apps", "config"):
        through = next((".".join(parts[:size]) for size in range(len(parts) - 1, 0, -1)
                        if (ROOT / Path(*parts[:size]).with_suffix(".py")).is_file()), None)
        shapes = {s for s in shapes if through and s[2].startswith(through.replace(".", "/") + ".py:")}
    return shapes


def judge(args, signature, shapes):
    if not shapes:
        return over_the_signature(args, signature)
    for count, keywords, where in sorted(shapes, key=lambda shape: shape[2]):
        why = difference(args, count, keywords)
        if why:
            return f"{why} ({where})"
    return ""


def read_all():
    gc.disable()  # millions of syntax nodes and no cycles among them: collecting doubles the run
    try:
        return _read_all()
    finally:
        gc.enable()


def _read_all():
    calls = by_owner(app_calls())
    broken, unread, checked = [], Counter(), 0
    for path, source in sources(sorted((ROOT / "tests").rglob("*.py"))):
        if b"setattr(" not in source and b"patch" not in source:
            continue
        for call, names, scopes in sites(source, path):
            found = target(call, names)
            if found is None:
                continue
            place, replacement = found
            if place is None:
                unread[replacement] += 1
                continue
            read = stand_in(replacement, scopes)
            if read is None:
                continue
            args, reason = read
            if args is None:
                unread["stand-in is " + reason] += 1
                continue
            owner = resolve(place.rpartition(".")[0])
            if isinstance(owner, (Manager, QuerySet)):
                unread["a queryset method"] += 1
                continue
            signature = real_parameters(place)
            if signature is MISSING:
                unread["the real one cannot be read"] += 1
                continue
            if signature is None:
                continue
            checked += 1
            why = judge(args, signature, calls_of(calls, place, owner))
            if why:
                broken.append(f"{path.relative_to(ROOT).as_posix()}:{call.lineno} {place}: {why}")
    return broken, unread, checked


def test_every_stand_in_fits_the_function_it_replaces():
    broken, unread, checked = read_all()
    summary = f"{checked} stand-ins checked, {sum(unread.values())} not checked: {dict(unread.most_common())}"
    warnings.warn(summary)
    assert checked > 1000, summary
    assert not broken, summary + "\n" + "\n".join(broken)
