"""Who may call each API route, read from the view itself: the facts the app READMEs are checked against.

Also every registered background task.
"""
import inspect
import os
import re
from functools import lru_cache
from importlib import import_module
from pathlib import Path

from celery import current_app
from django.urls import get_resolver

from . import view_guards

APPS = Path(__file__).resolve().parents[2] / "apps"
ACCOUNT_LESS = "signed-in person; account-less only where the space has no member accounts"
SIGNED_IN = {"IsAuthenticated", "IsBrowserSession", "IsActiveRequester", "MemberPersonOnly", "ActiveAccount",
             "ActiveAuthenticatedPermission"}
OTHERS = {frozenset({"DeviceRoutePermission"}): "a device's key",
          frozenset({"SignedServerReadPermission"}): "a signed API client",
          frozenset({"IsDeviceAccessToken"}): "signed-in person in the native app",
          frozenset({"IsAuthenticated", "IsDeviceAccessToken"}): "signed-in person in the native app"}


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


def check(path, view):
    """The one check this route always makes, in the README's words, or None when only the view can say."""
    if path.startswith("/api/v1/webhooks/"):
        return "the provider"
    if path.startswith("/control/"):
        return "superadmin, in the Django admin"
    if not inspect.isclass(view) or not hasattr(view, "permission_classes") or "get_permissions" in view_guards.words(view):
        return None
    names = {getattr(p, "__name__", "") for p in view.permission_classes}
    if "IsActiveSuperAdmin" in names:
        return "superadmin"
    if names <= {"AllowAny"}:
        if "uses_contact_path" in view_guards.words(view):
            return ACCOUNT_LESS
        return None if view_guards.asks_for_sign_in(view) else "public"
    if frozenset(names) in OTHERS:
        return OTHERS[frozenset(names)]
    always = view_guards.always(view)
    if always in ("superadmin", "Space Manager"):
        return always
    if always and view_guards.named_actions(view) <= {always}:
        return f"staff with `{always}`"
    if path.startswith("/api/v1/admin/"):
        return None  # a staff page: sign-in alone is never the whole answer
    return "signed-in person" if names <= SIGNED_IN and not view_guards.names_a_role(view) else None


def cell(app, paths, mounted):
    """The README's "Who may call it": one check only if every route of the row makes it, else the files to read."""
    found = {check(path, mounted[path]) for path in paths}
    if len(found) == 1 and None not in found:
        return found.pop()
    files = sorted({Path(*mounted[path].__module__.split(".")[1:]).with_suffix(".py") for path in paths})
    links = [f"[{f.name}]({os.path.relpath(APPS / f, APPS / app).replace(os.sep, '/')})" for f in files]
    more = f" and {len(links) - 3} more" if len(links) > 3 else ""
    why = "decided in the view, by space, record or role" if None in found else "differs per route"
    return f"{why}: see {', '.join(links[:3])}{more}"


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
    for path in sorted(APPS.rglob("*.py")):
        name = ".".join(path.relative_to(APPS.parent).with_suffix("").parts)
        if "@shared_task" in path.read_text(encoding="utf-8"):
            import_module(name)
    return set(current_app.tasks)
