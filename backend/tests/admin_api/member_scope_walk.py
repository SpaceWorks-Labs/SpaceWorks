"""Static walk over the staff API: which handlers name a member, and which reach a unit-scope step.

Each `api/v1/admin/` handler is followed through the `apps.*` functions, classes and serializers it references
(read from source with `ast`, so nothing needs a database). A handler is scoped when that walk reaches the
unit, grouping or payer scope modules.
"""
import ast
import importlib
import importlib.util
import re
from functools import lru_cache

from django.urls import get_resolver

SCOPE_MODULES = {"apps.makerspaces.member_unit_scope", "apps.groupings.scope", "apps.payments.unit_payer_scope"}
# Words that mean "this handler reads or changes a particular person".
MEMBER = re.compile(
    r"member_id|membership_id|member_name|member_email|requester|holder|sponsor|minor|guardian|borrower|"
    r"MakerspaceMembership\b|User\.objects|ImportedMember|InvitationRequest|owner_user_id|"
    r"user_id|payer|attendee|participant|assignee|operator|to_email|recipient|applicant|winner|signatory")
# Hooks and class attributes a DRF generic view uses without any handler naming them.
HOOKS = ("get_queryset", "get_object", "filter_queryset", "get_serializer_class", "get_serializer",
         "perform_create", "perform_update", "perform_destroy", "queryset", "serializer_class")
_OURS = ("apps.", "tests.")
# Ask about a limit only to show what is closed. They refuse and narrow nothing, so reaching one proves no scope step.
DISPLAY = {("apps.machines.unit_access", "people_to_show"),
           ("apps.hardware_requests.lending_privacy", "shown_code"),  # masks a refusal code, narrows no data
           ("apps.events.venue_fee_notice", "_may_handle")}  # picks who gets a notice, narrows nothing the route shows
METHODS = ("get", "post", "put", "patch", "delete")
_SKIP = re.compile(r"\.(models|migrations|rbac|permissions)($|[._])|^apps\.(accounts\.rbac|audit|core|openapi)")


@lru_cache(maxsize=None)
def _module(name):
    """(top-level definitions, imported names) of one module, or two empty dicts."""
    try:
        module = importlib.import_module(name)
        with open(module.__file__, encoding="utf-8") as handle:
            source = handle.read()
    except (ImportError, AttributeError, OSError, TypeError):  # TypeError: a namespace package has no file
        return {}, {}
    tree = ast.parse(source)
    defs = {node.name: node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    imports = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        source = importlib.util.resolve_name("." * node.level + (node.module or ""), module.__package__)
        if source.startswith(_OURS):
            for alias in node.names:
                imports[alias.asname or alias.name] = (source, alias.name)
    return defs, imports


def _resolve(module, name, depth=0):
    """(module, definition name) for `name` as seen from `module`; follows re-export barrels."""
    defs, imports = _module(module)
    if name in defs:
        return module, name
    if name in imports and depth < 6:
        source, original = imports[name]
        return _resolve(source, original, depth + 1)
    return None


@lru_cache(maxsize=None)
def _edges(module, name):
    """Definitions referenced by one definition: names, and `alias.attr` on imported modules."""
    node = _module(module)[0][name]
    imports = _module(module)[1]
    found = set()
    for child in ast.walk(node):
        target = None
        if isinstance(child, ast.Name):
            target = _resolve(module, child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id in imports:
            source, original = imports[child.value.id]
            target = _resolve(f"{source}.{original}", child.attr) or _resolve(source, child.attr)
        if target and target != (module, name):
            found.add(target)
    return found


def _targets(module, node):
    imports = _module(module)[1]
    for child in ast.walk(node):
        target = None
        if isinstance(child, ast.Name):
            target = _resolve(module, child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id in imports:
            source, original = imports[child.value.id]
            target = _resolve(f"{source}.{original}", child.attr) or _resolve(source, child.attr)
        if target:
            yield target


def _closure(parts):
    """(scoped, names a member) for the (module, AST node) pairs that make up one handler."""
    seen, words = _walk(parts)
    return any(module in SCOPE_MODULES for module, _name in seen), bool(MEMBER.search("\n".join(words)))


def _walk(parts):
    """The definitions one handler leads to, as (module, name), and their source."""
    queue, seen, words = [], set(), []
    for module, node in parts:
        words.append(ast.unparse(node))
        queue.extend(_targets(module, node))
    while queue:
        module, name = item = queue.pop()
        if item in seen or item in DISPLAY:
            continue
        seen.add(item)
        if module in SCOPE_MODULES or _SKIP.search(module):
            continue
        words.append(ast.unparse(_module(module)[0][name]))
        queue.extend(_edges(module, name))
    return seen, words


def _views(resolver):
    """Every staff view: all of `api/v1/admin/`, and any other route guarded by a staff permission class."""
    return (view for _path, view in _routes(resolver))


def _routes(resolver, prefix=""):
    for pattern in resolver.url_patterns:
        path = prefix + str(pattern.pattern)
        if hasattr(pattern, "url_patterns"):
            yield from _routes(pattern, path)
            continue
        view = getattr(pattern.callback, "view_class", None) or getattr(pattern.callback, "cls", None)
        view = view or pattern.callback
        if path.startswith("api/v1/admin/") or _staff_guarded(view):
            yield path, view


def _staff_guarded(view):
    return view.__module__.startswith("apps.") and any(
        "Staff" in cls.__name__ for cls in getattr(view, "permission_classes", ()))


def _superadmin_only(view):
    return any("SuperAdmin" in cls.__name__ or "Superadmin" in cls.__name__
               for cls in getattr(view, "permission_classes", ()))


def _members(view):
    """name -> [(module, node), ...] over the method resolution order of our own classes, nearest first."""
    found = {}
    for cls in getattr(view, "__mro__", ()):
        if not cls.__module__.startswith(_OURS):
            continue
        resolved = _resolve(cls.__module__, cls.__name__)
        if not resolved:
            continue
        module, name = resolved
        for item in _module(module)[0][name].body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                names = [item.name]
            elif isinstance(item, (ast.Assign, ast.AnnAssign)):
                names = [t.id for t in (item.targets if isinstance(item, ast.Assign) else [item.target])
                         if isinstance(t, ast.Name)]
            else:
                continue
            for key in names:
                found.setdefault(key, []).append((module, item))
    return found


# A framework method the handler calls, and the hooks of ours that it then runs.
IMPLIED = {"get_object": ("get_queryset", "queryset", "filter_queryset"), "filter_queryset": ("get_queryset", "queryset"),
           "get_serializer": ("get_serializer_class", "serializer_class")}


def _reach(members, names):
    """The nearest definition of each name and of every `self.x` / `super().x` it leads to."""
    queue, seen, parts = [(name, 0) for name in names], set(), []
    while queue:
        name, depth = queue.pop()
        if (name, depth) in seen:
            continue
        seen.add((name, depth))
        queue.extend((hook, 0) for hook in IMPLIED.get(name, ()))
        if depth >= len(members.get(name, ())):
            continue
        module, node = members[name][depth]
        parts.append((module, node))
        for child in ast.walk(node):
            if not isinstance(child, ast.Attribute):
                continue
            base = child.value
            if isinstance(base, ast.Call) and isinstance(base.func, ast.Name) and base.func.id == "super":
                if child.attr in METHODS and depth + 1 >= len(members.get(child.attr, ())):
                    queue.extend((hook, 0) for hook in HOOKS)  # the framework handler runs every hook
                queue.append((child.attr, depth + 1 if child.attr == name else 0))
            elif isinstance(base, ast.Name) and base.id in ("self", "cls"):
                queue.append((child.attr, 0))
    return parts


def _handlers(view):
    """(key, parts it runs, other hooks of the class) for each handler of one view."""
    if not isinstance(view, type):  # a function view wrapped by nothing DRF knows
        resolved = _resolve(view.__module__, view.__name__)
        if resolved:
            yield (f"{resolved[0].removeprefix('apps.')}.{resolved[1]}",
                   [(resolved[0], _module(resolved[0])[0][resolved[1]])], [])
        return
    resolved = _resolve(view.__module__, view.__name__)
    if not resolved:
        return
    module, name = resolved
    base = f"{module.removeprefix('apps.')}.{name}"
    node = _module(module)[0][name]
    if not isinstance(node, ast.ClassDef):
        yield base, [(module, node)], []
        return
    members = _members(view)
    generic = any(cls.__name__ == "GenericAPIView" for cls in view.__mro__)
    hooks = _reach(members, HOOKS) if generic else []
    own = [method for method in METHODS if method in members]
    for method in own:
        yield f"{base}.{method}", _reach(members, [method]), hooks
    inherited = [method for method in METHODS if method not in own and hasattr(view, method)
                 and method != "options"]
    if generic and inherited or not own:
        yield base, [(module, node), *_reach(members, HOOKS)], []


@lru_cache(maxsize=1)
def unscoped_member_handlers():
    """Sorted keys of staff handlers that name a member and reach no scope step."""
    found = set()
    for view in set(_views(get_resolver())):
        found.update(unscoped_handlers_of(view))
    return tuple(sorted(found))


def unscoped_handlers_of(view):
    if _superadmin_only(view):  # a platform superadmin is never unit-limited
        return []
    result = []
    for key, parts, hooks in _handlers(view):
        scoped, member = _closure(parts)
        if not scoped and (member or _closure([*parts, *hooks])[1]):
            result.append(key)
    return result
