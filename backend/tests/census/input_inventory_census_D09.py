"""D09 resolver inventory; schema decoding is deliberately distinct from HTTP proof.

No auth, tenancy, service or availability guard is patched by this census. Request
schemas are inspected with spectacular's fake view, never with a live API request.
"""
from dataclasses import dataclass
from functools import lru_cache
import inspect

from django.urls import URLPattern, URLResolver, get_resolver
from drf_spectacular.utils import OpenApiRequest, PolymorphicProxySerializer
from rest_framework import serializers
from rest_framework.generics import GenericAPIView

from tests.census.adapters.d09_schema import schema_view

WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# No category-wide exclusion may certify a route. Missing adapters stay failures.
# Any future exemption must use an exact Operation.key and a reviewable reason.
EXEMPTIONS = {}
GAPS = {
    "django_control": "Needs a real Django form/CSRF fixture.",
    "non_drf": "Needs a protocol/form fixture and a declared method contract.",
    "no_schema": "Needs a bodyless/signature fixture or a concrete request serializer.",
}


@dataclass(frozen=True)
class Operation:
    path: str
    method: str
    view_key: str
    callback: object
    name: str

    @property
    def bare_name(self):
        return self.name.rsplit(":", 1)[-1]  # 1290 sweep: d07_inputs.input_schema keys the D10 factory by bare URL name

    @property
    def key(self):
        return f"{self.method} {self.path} [{self.name}; {self.view_key}]"


def walk(patterns, prefix="", namespaces=()):
    for entry in patterns:
        path = prefix + str(entry.pattern)
        if isinstance(entry, URLResolver):
            child = namespaces + ((entry.namespace,) if entry.namespace else ())
            yield from walk(entry.url_patterns, path, child)
        elif isinstance(entry, URLPattern):
            name = ":".join((*namespaces, entry.name or "<unnamed>"))
            yield "/" + path.lstrip("^/"), entry.callback, name


def write_methods(callback):
    actions = getattr(callback, "actions", None)
    cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
    if actions is not None:
        return {method.upper() for method in actions} & WRITE_METHODS
    if cls is not None:
        return {method.upper() for method in getattr(cls, "http_method_names", ())
                if callable(getattr(cls, method, None))} & WRITE_METHODS
    # require_POST/require_http_methods preserve their contract in wrapper closures.
    current, seen = callback, set()
    while inspect.isfunction(current) and id(current) not in seen:
        seen.add(id(current))
        closed = inspect.getclosurevars(current).nonlocals
        for key in ("request_method_list", "allowed_methods"):
            values = closed.get(key)
            if isinstance(values, (tuple, list, set, frozenset)):
                return {str(method).upper() for method in values} & WRITE_METHODS
        current = getattr(current, "__wrapped__", None)
    return WRITE_METHODS  # Undeclared function callbacks cannot disappear as GET.


@lru_cache(maxsize=1)
def operations():
    """Include aliases and regex/router routes; never deduplicate by view class."""
    result = []
    for path, callback, name in walk(get_resolver().url_patterns):
        cls = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
        owner = cls or inspect.unwrap(callback)
        view_key = f"{owner.__module__}.{owner.__qualname__}"
        for method in sorted(write_methods(callback)):
            result.append(Operation(path, method, view_key, callback, name))
    assert len({item.key for item in result}) == len(result), "Duplicate resolver write identity"
    return tuple(sorted(result, key=lambda item: item.key))


def schema_variants(value):
    if isinstance(value, OpenApiRequest):
        return schema_variants(value.request)
    if isinstance(value, PolymorphicProxySerializer):
        variants = value.serializers
        variants = variants() if callable(variants) else variants
        variants = variants.values() if isinstance(variants, dict) else variants
        return tuple(item for variant in variants for item in schema_variants(variant))
    if isinstance(value, dict):
        return tuple(item for variant in value.values() for item in schema_variants(variant))
    if isinstance(value, type) and issubclass(value, serializers.BaseSerializer):
        return (value,)
    if isinstance(value, serializers.BaseSerializer):
        return (value,)
    return ()


@lru_cache(maxsize=None)
def request_schemas(operation):
    if operation.path.startswith("/control/"):
        return (), "django_control"
    if not hasattr(operation.callback, "cls"):
        return (), "non_drf"
    view, inspector = schema_view(operation)
    variants = schema_variants(inspector.get_request_serializer())
    # Documentation can use a projection (e.g. LoginRequestSerializer); exercise
    # the actual GenericAPIView serializer too, without executing its handler.
    getter = getattr(view, "get_serializer_class", None)
    unconfigured = (getattr(getter, "__func__", None) is GenericAPIView.get_serializer_class
                    and view.serializer_class is None)
    # StaffAPIView inherits the default getter even when its handler constructs
    # a documented input explicitly. Absence is classified below; assertions in
    # a custom getter still escape as genuine discovery failures.
    if callable(getter) and not unconfigured:
        runtime = getter()
        variants += tuple(item for item in schema_variants(runtime) if item not in variants)
    if not variants:
        # Reuse the shared factory's handler discovery for undocumented APIViews.
        # Lazy import avoids the D01 inventory -> request_schemas import cycle.
        from tests.census.inventory_census_D01 import handler_serializers
        variants = handler_serializers(operation)
    return variants, None if variants else "no_schema"


def instantiate(schema, **kwargs):
    if isinstance(schema, type):
        return schema(**kwargs)
    # Preserve many=True, custom constructor options and declared field overrides.
    import copy
    # A runtime adapter carries a live DRF request/view context. Preserve that
    # context while cloning the serializer and fields; deepcopy(Request) can
    # recurse through DRF's attribute proxy before a hostile probe runs.
    value = copy.deepcopy(schema, memo={id(schema.context): schema.context})
    # Serializer.data/context are read-only properties. Match constructor
    # storage when the annotation is an instance rather than a class; otherwise
    # the live factory fails before validating any generated body.
    attributes = {"data": "initial_data", "context": "_context"}
    for key, item in kwargs.items():
        setattr(value, attributes.get(key, key), item)
    for cached in ("_errors", "_validated_data", "_data"):
        value.__dict__.pop(cached, None)
    return value


def input_fields(serializer, prefix="", ancestors=()):
    """Visit nested/list/dict children; recursion is an explicit unsupported case."""
    kind = type(serializer)
    # Distinct many=True wrappers share the generic ListSerializer class. Their
    # identity must not falsely classify an ordinary nested list as recursive.
    marker = id(serializer) if isinstance(serializer, serializers.ListSerializer) else kind
    assert marker not in ancestors, f"Recursive input needs a bounded adapter: {kind}"
    lineage = (*ancestors, marker)
    if isinstance(serializer, serializers.ListSerializer):
        yield from input_fields(serializer.child, prefix + "[]", lineage)
        return
    for name, field in serializer.fields.items():
        if field.read_only:
            continue
        path = f"{prefix}.{name}".lstrip(".")
        yield path, field
        if isinstance(field, serializers.BaseSerializer):
            yield from input_fields(field, path, lineage)
        elif isinstance(field, (serializers.ListField, serializers.DictField,
                                serializers.ManyRelatedField)):
            yield from children(field, path + "[]", lineage)


def children(container, path, ancestors, containers=()):
    assert id(container) not in containers, "Recursive field container needs a bounded adapter"
    lineage = (*containers, id(container))
    child = getattr(container, "child", None) or container.child_relation
    yield path, child
    if isinstance(child, serializers.BaseSerializer):
        yield from input_fields(child, path, ancestors)
    elif isinstance(child, (serializers.ListField, serializers.DictField,
                            serializers.ManyRelatedField)):
        yield from children(child, path + "[]", ancestors, lineage)


def codes(detail):
    """Retain all codes, including their multiplicity, in deterministic key order."""
    if isinstance(detail, dict):
        return tuple(code for key in sorted(detail) for code in codes(detail[key]))
    if isinstance(detail, (tuple, list)):
        return tuple(code for value in detail for code in codes(value))
    return (detail,)
