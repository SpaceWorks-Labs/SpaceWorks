"""Who may call each API route, read from the view itself: the facts the app READMEs are checked against.

Also every registered background task.
"""
import ast
import inspect
import re
import sys
import textwrap
from functools import lru_cache
from importlib import import_module
from pathlib import Path

from celery import current_app
from django.urls import get_resolver

from .view_guards import ACTIONS, guards

OWN_PAGES = ("/api/v1/auth/", "/api/v1/member/", "/api/v1/public/", "/api/public/", "/api/v1/webhooks/",
             "/api/v1/device/")
ACCOUNT_LESS = "account-less only where the space has no member accounts"
AUDIENCES = {"IsAuthenticated": "signed-in person", "IsActiveStaff": "staff",
             "HasMakerspaceAction": "staff", "IsActiveSuperAdmin": "superadmin", "IsActiveRequester": "signed-in person",
             "DeviceRoutePermission": "a device's key", "SignedServerReadPermission": "a signed API client",
             "IsDeviceAccessToken": "signed-in person in the native app", "IsBrowserSession": "signed-in person"}


def _path(pattern):
    text = re.sub(r"<(?:\w+:)?(\w+)>", r"{\1}", pattern)
    return "/" + re.sub(r"[\^$]|\\Z", "", text)


def _walk(patterns, prefix=""):
    for item in patterns:
        text = prefix + str(item.pattern)
        if hasattr(item, "url_patterns"):
            yield from _walk(item.url_patterns, text)
        else:
            view = getattr(item.callback, "view_class", None) or getattr(item.callback, "cls", None) or item.callback
            yield _path(text), view


def routes():
    """{path: view} for every mounted API route."""
    return {path: view for path, view in _walk(get_resolver().url_patterns) if path.startswith(("/api/", "/control/"))}


def _source_actions(thing, seen):
    """Actions named in a class or function, and in what it uses from its own module."""
    if thing in seen or not getattr(thing, "__module__", "").startswith("apps."):
        return set()
    seen.add(thing)
    try:
        tree = ast.parse(textwrap.dedent(inspect.getsource(thing)))
    except (OSError, TypeError, SyntaxError):
        return set()
    space, found = vars(sys.modules[thing.__module__]), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in ACTIONS and ast.unparse(node.value).endswith("Action"):
            found.add(node.attr)
        elif isinstance(node, ast.Name):
            used = space.get(node.id)
            if (inspect.isfunction(used) or inspect.isclass(used)) and used.__module__ == thing.__module__:
                found |= _source_actions(used, seen)
    return found


def actions(path, view):
    """The staff actions this route's own view asks for. A person's own page or a public route asks for none."""
    if path.startswith(OWN_PAGES) or "AllowAny" in _permissions(view):
        return set()
    seen = set()
    named = (_source_actions(base, seen) for base in (view.__mro__ if inspect.isclass(view) else [view]))
    return set().union(*named, *(found & ACTIONS for found in guards(view).values()))


def _permissions(view):
    return [getattr(p, "__name__", "") for p in getattr(view, "permission_classes", [])]


def _by_permission(path, view):
    """The audience the permission classes alone give."""
    names = _permissions(view)
    if path.startswith("/api/v1/webhooks/"):
        return "the provider"
    if path.startswith("/control/"):
        return "superadmin, in the Django admin"
    if not names or "AllowAny" in names:
        return "public"
    if "IsActiveSuperAdmin" in names:
        return "superadmin"
    if path.startswith("/api/v1/admin/"):
        return "staff"
    known = [AUDIENCES[name] for name in names if name in AUDIENCES]
    return known[-1] if known else "its own check, see the view"


def audience(path, view):
    """Everyone this route serves, by the check each of its methods really makes, not only by sign-in."""
    base, found = _by_permission(path, view), set()
    for checks in guards(view).values() or [set()]:
        if base in ("the provider", "superadmin", "superadmin, in the Django admin"):
            found.add(base)
        elif base == "public":
            found |= {"signed-in person", ACCOUNT_LESS} if "account-less" in checks else {base}
        elif checks & {"superadmin", "Space Manager"}:
            found |= {"superadmin"} if "superadmin" in checks else {"Space Manager"}
        elif base == "signed-in person" and actions(path, view):
            found.add("staff")
        else:
            found.add(base)
    return found


def group(paths):
    """{prefix: routes}: the README rows. The prefix ends at the first segment after the space, or at four."""
    rows = {}
    for path in paths:
        parts = path.strip("/").split("/")
        first = next((i for i, part in enumerate(parts) if part.startswith("{")), None)
        cut = 4
        if first is not None:
            named = "makerspace" in parts[first] or "slug" in parts[first] or parts[first] == "{pk}" and first < 5
            cut = max(first + 2, 4) if named else first
        rows.setdefault("/" + "/".join(parts[:cut]), []).append(path)
    return rows


@lru_cache
def registered_tasks():
    """Celery's task names, once every module that declares one is imported (the worker's own loader needs a database)."""
    apps = Path(__file__).resolve().parents[2] / "apps"
    for path in sorted(apps.rglob("*.py")):
        name = ".".join(path.relative_to(apps.parent).with_suffix("").parts)
        if "@shared_task" in path.read_text(encoding="utf-8"):
            import_module(name)
    return set(current_app.tasks)
