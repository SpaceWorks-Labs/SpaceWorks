"""D01 discovery: mounted writes, documented/runtime serializers and nested inputs.

Reuse the resolver walker shared by D09. No URL list or generated OpenAPI snapshot
is an enrollment oracle. A failed constructor is a named coverage failure.
"""
import ast
from functools import lru_cache

from rest_framework import serializers as s

from tests.census.input_inventory_census_D09 import (
    instantiate, operations,
)
from tests.census.adapters.d01_schema import request_schemas
from tests.census.adapters.d01_source import handler_serializers

# Exact operation keys only; no app/prefix/field-type blanket exemptions.
EXEMPTIONS = {
    "DELETE /api/v1/admin/categories/<int:pk> [admin-category-detail; apps.admin_api.views_categories.CategoryDetailView]":
        "views_categories.CategoryDetailView inherits DestroyModelMixin.destroy: no input serializer; perform_destroy audits deletion.",
    "POST /api/v1/admin/api-clients/<int:pk>/rotate-secret [admin-api-client-rotate-secret; apps.admin_api.api_client_views.ApiClientRotateSecretView]":
        "api_client_views.ApiClientRotateSecretView.post consumes no body; ApiClientSerializer(client) serializes its response only.",
    "POST /api/v1/admin/makerspace/<int:makerspace_id>/email-logs/<int:pk>/retry [admin-email-log-retry; apps.admin_api.views_email_logs.EmailLogRetryView]":
        "views_email_logs.EmailLogRetryView.post retries the path-selected log; request=None and registry_bodyless.BODYLESS_POSTS agree.",
    "POST /api/v1/admin/makerspace/<int:makerspace_id>/verify-domain [makerspace-verify-domain; apps.admin_api.views_domain_verification.MakerspaceVerifyDomainView]":
        "views_domain_verification.MakerspaceVerifyDomainView.post verifies saved settings; request=None and BODYLESS_POSTS agree.",
    "POST /api/v1/admin/makerspaces/<int:makerspace_id>/image-adapter/test [admin-image-adapter-test; apps.card_designs.views_image_adapter.SpaceImageAdapterTestView]":
        "views_image_adapter.SpaceImageAdapterTestView.post tests saved provider settings; request=None and BODYLESS_POSTS agree.",
    "POST /api/v1/admin/platform/image-adapter/test [admin-platform-image-adapter-test; apps.card_designs.views_image_adapter.PlatformImageAdapterTestView]":
        "views_image_adapter.PlatformImageAdapterTestView.post tests saved provider settings; request=None and BODYLESS_POSTS agree.",
}


def qualified(value):
    cls = value if isinstance(value, type) else type(value)
    return cls.__module__ + "." + cls.__qualname__


def resolve_reference(node, namespace):
    if isinstance(node, ast.Name):
        return namespace.get(node.id)
    if isinstance(node, ast.Attribute):
        parent = resolve_reference(node.value, namespace)
        return getattr(parent, node.attr, None) if parent is not None else None
    return None


@lru_cache(maxsize=None)
def schemas(operation):
    """Return every candidate and all mapping failures, including schema failures."""
    found, errors = {}, []
    try:
        variants, gap = request_schemas(operation)
        if gap:
            errors.append(("request_schema", gap))
        for index, variant in enumerate(variants):
            # Distinct instances may carry different children or field options.
            # In particular all many=True serializers have type ListSerializer.
            found[f"schema:{index}:{qualified(variant)}"] = variant
    except Exception as error:
        errors.append(("request_schema", type(error).__name__, str(error)))
    # request_schemas already selects method-bound input constructors. Adding
    # every handler reference here used to enroll response-only serializers.
    return tuple(sorted(found.items())), tuple(errors)


def writable_fields(root, path=(), lineage=()):
    cls = type(root)
    assert cls not in lineage, (qualified(root), "recursive input needs a finite fixture")
    lineage = (*lineage, cls)
    if isinstance(root, s.ListSerializer):
        yield path, root
        yield from writable_fields(root.child, (*path, 0), lineage)
        return
    for name, field in root.fields.items():
        if field.read_only:
            continue
        current = (*path, name)
        yield current, field
        if isinstance(field, s.ListSerializer):
            yield from writable_fields(field.child, (*current, 0), lineage)
        elif isinstance(field, s.BaseSerializer):
            yield from writable_fields(field, current, lineage)
        elif isinstance(field, (s.ListField, s.DictField, s.ManyRelatedField)):
            yield from container_fields(field, current, lineage)


def container_fields(field, path, lineage):
    child = getattr(field, "child", None)
    if child is None:
        child = field.child_relation
    assert child is not field, (path, "recursive container needs a finite fixture")
    key = "entry"
    if isinstance(field, s.DictField):
        from tests.census.adapters.d01_domain_fields import domain_for
        from tests.census.adapters.d01_function_validators import function_fixture
        domain = domain_for(field)
        fixture = function_fixture(field)
        if domain is not None and domain.entry_key is not None:
            key = domain.entry_key
        elif fixture is not None:
            key = fixture.entry_key
    current = (*path, key if isinstance(field, s.DictField) else 0)
    yield current, child
    if isinstance(child, s.BaseSerializer):
        yield from writable_fields(child, current, lineage)
    elif isinstance(child, (s.ListField, s.DictField, s.ManyRelatedField)):
        yield from container_fields(child, current, lineage)


def payload_at(path, value):
    for part in reversed(path):
        value = [value] if isinstance(part, int) else {part: value}
    return value


def value_at(value, path):
    for part in path:
        value = value[part]
    return value


def field_label(path):
    return ".".join(str(part) for part in path) or "<root>"


def decoder(variant, **kwargs):
    # partial suppresses unrelated required fields only, preserving the actual
    # field validators. Object/service validation is the separate HTTP obligation.
    kwargs.setdefault("partial", True)
    return instantiate(variant, **kwargs)


def error_codes(value):
    if isinstance(value, dict):
        return {key: error_codes(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [error_codes(item) for item in value]
    return value.code


def count_inventory():
    totals = {"operations": len(operations()), "schema_bindings": 0,
              "writable_field_bindings": 0, "mapping_errors": 0}
    for operation in operations():
        variants, errors = schemas(operation)
        totals["mapping_errors"] += sum(error not in {
            ("request_schema", "no_input"), ("request_schema", "non_drf")
        } for error in errors)
        for name, variant in variants:
            totals["schema_bindings"] += 1
            try:
                totals["writable_field_bindings"] += len(tuple(writable_fields(decoder(variant))))
            except Exception:
                totals["mapping_errors"] += 1
    return totals
