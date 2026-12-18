"""Bind every D09 request serializer before HTTP probes depend on its fields."""
import traceback

import pytest
from rest_framework import serializers

from tests.census.input_inventory_census_D09 import (
    GAPS, instantiate, operations, request_schemas,
)

pytestmark = pytest.mark.area_api_contract


def bind_fields(field, path, failures, ancestors=()):
    """Include read-only fields and nested containers; stop recursive schemas."""
    if isinstance(field, serializers.ListSerializer):
        bind_fields(field.child, path + "[]", failures, ancestors)
    elif isinstance(field, serializers.BaseSerializer):
        kind = type(field)
        if kind in ancestors:
            return
        qualified = f"{kind.__module__}.{kind.__qualname__}"
        try:
            fields = field.fields
        except Exception:
            failures.append(f"{path} ({qualified}):\n{traceback.format_exc()}")
            return
        for name, child in fields.items():
            bind_fields(child, f"{path}.{name}", failures, (*ancestors, kind))
    elif isinstance(field, (serializers.ListField, serializers.DictField)):
        bind_fields(field.child, path + "[]", failures, ancestors)
    elif isinstance(field, serializers.ManyRelatedField):
        bind_fields(field.child_relation, path + "[]", failures, ancestors)


def test_every_d09_inventoried_serializer_binds_all_fields(record_property):
    # Keep discovery inside the test: one invalid lazy field must be a named
    # regression failure, rather than aborting collection of the entire batch.
    failures, inventoried, classified = [], [], {}
    for operation in operations():
        try:
            variants, gap = request_schemas(operation)
        except Exception:
            failures.append(f"{operation.key}:\n{traceback.format_exc()}")
            continue
        if gap is not None:
            assert variants == () and gap in GAPS, (operation.key, variants, gap)
            classified[operation.key] = gap
            continue  # A named D09 gap earns no HTTP or field-binding credit.
        assert variants, (operation.key, "Schema discovery returned neither serializers nor a gap")
        for index, schema in enumerate(variants):
            path = f"{operation.key} schema:{index}"
            inventoried.append(path)
            try:
                root = instantiate(schema)
            except Exception:
                failures.append(f"{path}:\n{traceback.format_exc()}")
                continue
            bind_fields(root, path, failures)
    record_property("tree_fix_1_schema_gaps", classified)
    assert inventoried, "D09 discovered no request serializers"
    assert failures == [], "\n\n".join(failures)
