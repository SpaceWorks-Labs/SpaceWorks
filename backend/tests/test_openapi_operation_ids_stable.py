"""Published OpenAPI operation ids never change (decision 2157, line-web-01-r3 F2).

A client generated from `frontend/openapi-schema.json` calls methods named after these ids. Turning a
list into the paged envelope once made drf-spectacular rename six GETs from `_list` to `_retrieve`;
this guard compares a fresh schema with the committed snapshot for every operation present in both.
Operations added or removed are not this test's concern.
"""

import json
from collections import Counter
from pathlib import Path

import pytest
from drf_spectacular.generators import SchemaGenerator

SNAPSHOT = Path(__file__).resolve().parents[2] / "frontend" / "openapi-schema.json"
METHODS = {"get", "put", "post", "patch", "delete", "head", "options", "trace"}


def _operation_ids(schema):
    return {
        (path, method): operation["operationId"]
        for path, item in schema["paths"].items()
        for method, operation in item.items()
        if method in METHODS and "operationId" in operation
    }


@pytest.fixture(scope="module")
def schemas():
    fresh = SchemaGenerator().get_schema(request=None, public=True)
    committed = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return _operation_ids(fresh), _operation_ids(committed)


def test_every_published_operation_keeps_its_id(schemas):
    fresh, committed = schemas
    changed = {
        key: (committed[key], fresh[key])
        for key in fresh.keys() & committed.keys()
        if fresh[key] != committed[key]
    }
    assert changed == {}


def test_no_two_operations_share_an_id(schemas):
    fresh, _ = schemas
    duplicates = [name for name, count in Counter(fresh.values()).items() if count > 1]
    assert duplicates == []
