"""Construction-family inventory; exact mounted gaps are retained in both guards."""
from functools import lru_cache

from rest_framework import serializers as s

from tests.census.adapters.d09_documents import declaration
from tests.census.input_inventory_census_D09 import input_fields, instantiate, operations, request_schemas


@lru_cache(maxsize=1)
def document_fields():
    result, gaps = [], {}
    for operation in operations():
        if not hasattr(operation.callback, "cls") or operation.path.startswith("/control/"):
            continue
        try:
            schemas, _gap = request_schemas(operation)
            for index, schema in enumerate(schemas):
                for path, field in input_fields(instantiate(schema)):
                    if isinstance(field, s.JSONField) and declaration(field) is not None:
                        result.append((operation, index, path, schema))
        except Exception as error:
            gaps[operation.key] = f"{type(error).__name__}: {error}"
    identities = [(op.key, index, path) for op, index, path, _schema in result]
    assert len(identities) == len(set(identities)), "A mounted JSON input was overwritten"
    return tuple(result), gaps


def family(operation):
    if operation.path.startswith("/control/"):
        return "django_control_forms"
    if not hasattr(operation.callback, "cls"):
        return "non_drf_protocols"
    try:
        schemas, gap = request_schemas(operation)
        if gap or not schemas:
            return "undeclared_or_raw_protocol"
        kinds = {schema if isinstance(schema, type) else type(schema) for schema in schemas}
        if len(kinds) > 1:
            return "polymorphic_inputs"
        fields = [field for schema in schemas for _path, field in input_fields(instantiate(schema))]
        if any(isinstance(field, s.JSONField) for field in fields):
            return "json_documents"
        if any(isinstance(field, (s.BaseSerializer, s.ListField, s.DictField)) for field in fields):
            return "nested_inputs"
        return "scalar_or_cross_field_facts"
    except Exception:
        return "schema_discovery_gap"


def family_counts(candidates, unresolved, built):
    assert set(unresolved).isdisjoint(built)
    assert {operation.key for operation in candidates} == set(unresolved) | set(built)
    counts = {}
    for operation in candidates:
        row = counts.setdefault(family(operation), {"attempted": 0, "constructed": 0, "missing": 0})
        row["attempted"] += 1
        row["missing" if operation.key in unresolved else "constructed"] += 1
    assert sum(row["attempted"] for row in counts.values()) == len(candidates)
    return counts
