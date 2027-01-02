"""Response-only serializer relations (D07 inventory, obligation 4).

`runtime_relations()` lists every writable relation of every serializer class, including the FKs a ModelSerializer
synthesizes for a response page/result. A relation of a serializer that no operation ever accepts as REQUEST input
cannot be addressed by a client, so there is no foreign id to conceal. That premise is computed here, not asserted:

* the closure of serializer classes reachable from any operation's request serializer (drf-spectacular's
  `get_request_serializer`, including nested/list children and `extend_schema(parameters=[Serializer])`), and
* the names of serializer classes constructed with `data=` anywhere in `apps/` (a handler validating by hand).

A serializer outside both is response-only; the probe fails the moment an operation starts using it as input.
"""
import ast
from functools import lru_cache

from rest_framework import serializers

from tests.census.inventory_census_D07 import operations
from tests.census.source_census_D07 import source_trees

WRITE = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def qualified(cls):
    return cls.__module__ + "." + cls.__qualname__


def members(declared):
    """Serializer classes named by a spectacular request/parameter declaration (class, instance, dict, list)."""
    if declared is None:
        return
    if isinstance(declared, dict):
        for value in declared.values():
            yield from members(value)
    elif isinstance(declared, (list, tuple, set, frozenset)):
        for value in declared:
            yield from members(value)
    elif isinstance(declared, serializers.BaseSerializer):
        yield type(declared)
        fields = getattr(declared, "fields", {}) if not isinstance(declared, serializers.ListSerializer) else {}
        if isinstance(declared, serializers.ListSerializer):
            yield from members(declared.child)
        for field in fields.values():
            if isinstance(field, serializers.BaseSerializer):
                yield from members(field)
    elif isinstance(declared, type) and issubclass(declared, serializers.BaseSerializer):
        try:
            yield from members(declared())
        except Exception:  # a class that needs constructor context is still itself an input
            yield declared


@lru_cache(maxsize=1)
def input_closure():
    """(set of qualified class names reachable as input, tuple of inspection errors)."""
    from drf_spectacular.drainage import get_override
    from tests.census.adapters.d09_schema import schema_view
    found, errors = set(), []
    for op in operations(api_only=False):
        if getattr(op.callback, "cls", None) is None:
            continue
        try:
            view, inspector = schema_view(op)
            handler = getattr(view, getattr(op.callback, "actions", {}).get(op.method.lower(), op.method.lower()))
            declared = [get_override(handler, "parameters")]
            if op.method in WRITE:
                declared.append(inspector.get_request_serializer())
            found.update(qualified(cls) for cls in members(declared))
        except Exception as exc:
            errors.append((op.key, type(exc).__name__, str(exc)[:120]))
    return frozenset(found), tuple(errors)


@lru_cache(maxsize=1)
def data_constructed_names():
    """Simple names of classes called with a `data=` keyword anywhere in apps/ (manual validation)."""
    names = set()
    for _path, tree in source_trees():
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and any(keyword.arg == "data" for keyword in node.keywords):
                names.add(getattr(node.func, "id", getattr(node.func, "attr", "")))
    return frozenset(names)


def serializer_class(name):
    import importlib
    module, _dot, qualname = name.rpartition(".")
    return getattr(importlib.import_module(module), qualname)


def is_input(name):
    """True when an operation (or hand validation) can accept this serializer class, or one inheriting it, as input."""
    closure, _errors = input_closure()
    cls = serializer_class(name)
    inheriting = {qualified(sub) for sub in closure_classes(closure) if issubclass(sub, cls)}
    return bool(inheriting) or cls.__name__ in data_constructed_names()


@lru_cache(maxsize=1)
def closure_classes(closure):
    classes = []
    for name in closure:
        try:
            classes.append(serializer_class(name))
        except (ImportError, AttributeError):
            continue
    return tuple(classes)


def declarations_of(serializer, field):
    """`(relative file, line, constructor)` of the explicit `*RelatedField(...)` that declares `field` on a serializer class
    or its bases: exactly what `bound_related_declarations` credits, for a lane's RELATED_DECLARATIONS shard export."""
    import inspect
    from pathlib import Path

    from tests.census.inventory_census_D07 import BACKEND
    from tests.census.source_census_D07 import source_trees
    trees, found = dict(source_trees()), set()
    for cls in serializer.__mro__:
        filename = None if cls.__module__ == "builtins" else inspect.getsourcefile(cls)
        if filename is None or not Path(filename).resolve().is_relative_to(BACKEND):
            continue
        relative = Path(filename).resolve().relative_to(BACKEND).as_posix()
        if "site-packages" in Path(relative).parts:
            continue  # an installed library inside a local virtualenv under backend/, never project source
        for node in ast.walk(trees[relative]):
            if isinstance(node, ast.ClassDef) and node.name == cls.__name__:
                for item in node.body:
                    if (isinstance(item, ast.Assign) and isinstance(item.value, ast.Call)
                            and any(isinstance(target, ast.Name) and target.id == field for target in item.targets)):
                        constructor = getattr(item.value.func, "attr", getattr(item.value.func, "id", ""))
                        if constructor.endswith("RelatedField"):
                            found.add((relative, item.value.lineno, constructor))
    return found
