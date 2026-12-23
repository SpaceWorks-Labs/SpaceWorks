"""Static walk over the staff API: which handlers name a member, and which reach a unit-scope step.

Each `api/v1/admin/` handler is followed through the `apps.*` functions, classes and serializers it references
(read from source with `ast`, so nothing needs a database). A handler is scoped when that walk reaches the
unit, grouping or payer scope modules.
"""
import ast
import importlib
import re
from functools import lru_cache

from django.urls import get_resolver

SCOPE_MODULES = {"apps.makerspaces.member_unit_scope", "apps.groupings.scope", "apps.payments.unit_payer_scope"}
# Words that mean "this handler reads or changes a particular person".
MEMBER = re.compile(
    r"member_id|membership_id|member_name|member_email|requester|holder|sponsor|minor|guardian|borrower|"
    r"MakerspaceMembership\b|User\.objects|ImportedMember|InvitationRequest|owner_user_id")
METHODS = ("get", "post", "put", "patch", "delete")
_SKIP = re.compile(r"\.(models|migrations|rbac|permissions)($|[._])|^apps\.(accounts\.rbac|audit|core|openapi)")


@lru_cache(maxsize=None)
def _module(name):
    """(top-level definitions, imported names) of one module, or two empty dicts."""
    try:
        module = importlib.import_module(name)
        with open(module.__file__, encoding="utf-8") as handle:
            source = handle.read()
    except (ImportError, AttributeError, OSError):
        return {}, {}
    tree = ast.parse(source)
    defs = {node.name: node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    imports = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("apps") and not node.level:
            for alias in node.names:
                imports[alias.asname or alias.name] = (node.module, alias.name)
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


def _closure(start_module, start_node):
    """(scoped, names a member) for a starting AST node."""
    imports = _module(start_module)[1]
    queue, seen, words = [], set(), [ast.unparse(start_node)]
    for child in ast.walk(start_node):
        target = None
        if isinstance(child, ast.Name):
            target = _resolve(start_module, child.id)
        elif isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name) and child.value.id in imports:
            source, original = imports[child.value.id]
            target = _resolve(f"{source}.{original}", child.attr) or _resolve(source, child.attr)
        if target:
            queue.append(target)
    while queue:
        module, name = item = queue.pop()
        if item in seen:
            continue
        seen.add(item)
        if module in SCOPE_MODULES:
            return True, True
        if _SKIP.search(module):
            continue
        words.append(ast.unparse(_module(module)[0][name]))
        queue.extend(_edges(module, name))
    return False, bool(MEMBER.search("\n".join(words)))


def _views(resolver, prefix=""):
    for pattern in resolver.url_patterns:
        path = prefix + str(pattern.pattern)
        if hasattr(pattern, "url_patterns"):
            yield from _views(pattern, path)
        elif path.startswith("api/v1/admin/"):
            view = getattr(pattern.callback, "view_class", None) or getattr(pattern.callback, "cls", None)
            yield view or pattern.callback


def _superadmin_only(view):
    return any("SuperAdmin" in cls.__name__ or "Superadmin" in cls.__name__
               for cls in getattr(view, "permission_classes", ()))


def _handlers(view):
    """(key, module, AST node) for each handler; a generic view is judged as a whole class."""
    resolved = _resolve(view.__module__, view.__name__)
    if not resolved:
        return
    module, name = resolved
    node = _module(module)[0][name]
    methods = [item for item in getattr(node, "body", ()) if isinstance(item, ast.FunctionDef) and item.name in METHODS]
    if not methods:
        yield f"{module.removeprefix('apps.')}.{name}", module, node
        return
    shared = [item for item in node.body if not (isinstance(item, ast.FunctionDef) and item.name in METHODS)]
    helpers = [item for item in shared if isinstance(item, ast.FunctionDef)]
    for method in methods:
        called = {child.attr for child in ast.walk(method) if isinstance(child, ast.Attribute)}
        body = [method, *(item for item in helpers if item.name in called)]
        yield (f"{module.removeprefix('apps.')}.{name}.{method.name}", module,
               ast.Module(body=body, type_ignores=[]))


@lru_cache(maxsize=1)
def unscoped_member_handlers():
    """Sorted keys of staff handlers that name a member and reach no scope step."""
    found = set()
    for view in set(_views(get_resolver())):
        if _superadmin_only(view):  # a platform superadmin is never unit-limited
            continue
        for key, module, node in _handlers(view):
            scoped, member = _closure(module, node)
            if member and not scoped:
                found.add(key)
    return tuple(sorted(found))
