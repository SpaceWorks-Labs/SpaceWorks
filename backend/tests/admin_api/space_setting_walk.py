"""Static walk: which staff writes change something that holds for the whole space, and which ask for the whole space.

Built on `member_scope_walk`, which looks for handlers that name a MEMBER. A setting names nobody, so a money setting
could stay open to a role limited to one unit without that walk noticing (unit-scope-3 r2 F1). Here a write handler
counts when the code it runs asks for `MANAGE_MAKERSPACE`, or writes a row that holds one makerspace's settings.
Every route of ours is read, whatever its path or permission class.
"""
import ast
from functools import lru_cache

from django.apps import apps
from django.db import models
from django.urls import get_resolver

from tests.admin_api import member_scope_walk as walk

WRITES = ("post", "put", "patch", "delete")
SAVES = {"save", "create", "update", "get_or_create", "update_or_create", "delete", "bulk_create", "bulk_update"}
#: How many calls away the gate, the write and the check may be. Nearly everything reads some setting further away.
GATE_CALLS, WRITE_CALLS, CHECK_CALLS = 6, 2, 5
# What the framework runs when a view's own handler hands over with `super()`.
FRAMEWORK = {"post": ["create"], "put": ["update"], "patch": ["partial_update", "update"], "delete": ["destroy"]}
# Reaching one of these exact functions means the handler asks whether the actor covers the whole space.
WHOLE_SPACE = {
    *(("apps.makerspaces.member_unit_scope", name) for name in (
        "require_space_wide", "require_space_wide_any", "holds_space_wide")),
    *(("apps.makerspaces.settings_authority", name) for name in ("assert_setting_write", "decide")),
}


@lru_cache(maxsize=1)
def settings_models():
    """Models with one row per makerspace: by definition a setting of the whole space."""
    found = set()
    for model in apps.get_models():
        for field in model._meta.get_fields():
            if (isinstance(field, models.OneToOneField) and not field.auto_created
                    and field.related_model._meta.label == "makerspaces.Makerspace"):
                found.add(model.__name__)
    return frozenset(found)


def _asks_whole_space(parts):
    """Does the handler reach one of the whole-space checks within CHECK_CALLS calls?

    Further away a check belongs to something else: changing a role may reissue a card, which queues a wallet job,
    which asks about its own creator.
    """
    level, seen = {target for module, node in parts for target in walk._targets(module, node)}, set()
    for _call in range(CHECK_CALLS):
        if level & WHOLE_SPACE:
            return True
        seen |= level
        level = {target for module, name in level
                 if not walk._SKIP.search(module) and module not in walk.SCOPE_MODULES
                 for target in walk._edges(module, name)} - seen
    return False


def _near(parts, calls):
    """The handler's own code and the helpers of the same app up to `calls` calls away."""
    near, seen = [node for _module, node in parts], set()
    level = {(home, target) for module, node in parts for home in [_app(module)] for target in walk._targets(module, node)}
    for _depth in range(calls):
        found = set()
        for home, (module, name) in level:
            if _app(module) != home or (module, name) in seen or walk._SKIP.search(module):
                continue
            seen.add((module, name))
            near.append(walk._module(module)[0][name])
            found |= {(home, target) for target in walk._edges(module, name)}
        level = found
    return near


def _app(module):
    return ".".join(module.split(".")[:2])


def _gates_on_space(node):
    return any(isinstance(child, ast.Attribute) and child.attr == "MANAGE_MAKERSPACE" for child in ast.walk(node))


def _writes_setting(node):
    """The definition names a settings model and saves something."""
    names = {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}
    return bool(names & settings_models()) and any(
        isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) and child.func.attr in SAVES
        for child in ast.walk(node))


def _handed_over(view, method, parts):
    """The view's own `create`, `update` or `destroy`, when its handler for `method` calls `super()`."""
    calls_super = any(isinstance(child, ast.Call) and isinstance(child.func, ast.Name) and child.func.id == "super"
                      for _module, node in parts for child in ast.walk(node))
    return walk._reach(walk._members(view), FRAMEWORK[method]) if calls_super and method in FRAMEWORK else []


def open_setting_writes_of(view):
    if walk._superadmin_only(view):  # a platform superadmin is never unit-limited
        return []
    found = []
    for key, parts, hooks in walk._handlers(view):
        method = key.rsplit(".", 1)[-1]
        if method in walk.METHODS and method not in WRITES:
            continue
        if method not in walk.METHODS and not any(hasattr(view, name) for name in WRITES):
            continue
        parts = [*parts, *hooks, *_handed_over(view, method, parts)]
        opens = any(map(_gates_on_space, _near(parts, GATE_CALLS))) or any(map(_writes_setting, _near(parts, WRITE_CALLS)))
        if opens and not _asks_whole_space(parts):
            found.append(key)
    return found


def views(resolver):
    """Every view of ours the resolver serves. `member_scope_walk` reads staff routes only, which left out a route
    outside `api/v1/admin/` with the default permission class (unit-scope-3 r3 F4)."""
    for pattern in resolver.url_patterns:
        if hasattr(pattern, "url_patterns"):
            yield from views(pattern)
            continue
        view = getattr(pattern.callback, "view_class", None) or getattr(pattern.callback, "cls", None) or pattern.callback
        if getattr(view, "__module__", "").startswith(walk._OURS):
            yield view


@lru_cache(maxsize=1)
def open_setting_writes():
    """Sorted keys of writes that change a setting of the space and never ask for the whole space."""
    return tuple(sorted({key for view in set(views(get_resolver())) for key in open_setting_writes_of(view)}))
