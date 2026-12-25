"""Decision 2215: the API description says the kind of answer each view really gives (list, page, object, nothing).

The web client's calls are compared with the description (`frontend/src/test/apiCallShapes.guard.test.ts`), so a
description that is wrong would hide a screen that breaks on the real answer.
"""
import ast
import re

import pytest
from drf_spectacular.generators import SchemaGenerator

from .answer_shapes import answer_kinds, body_kinds

# "METHOD path": why the description may differ from the code.
_LEGACY = "`page` answers a page; without it, the older array (the description says so in words)"
REVIEWED = {
    "GET /api/v1/admin/card-designs/{pk}/asset-library": _LEGACY,
    "GET /api/v1/admin/card-designs/{pk}/holders": _LEGACY,
    "GET /api/v1/admin/makerspace/{makerspace_id}/adapter-credentials": _LEGACY,
    "GET /api/v1/admin/makerspaces/{makerspace_id}/card-templates": _LEGACY,
    "GET /api/v1/member/machine-jobs": _LEGACY,
    "GET /api/v1/booking-integration/bookings/{pk}/": "one helper serves the list and, with `detail=True`, the single row",
}

READABLE_SHARE = 0.6


def _described(schema, components, depth=0):
    if not schema or depth > 8:
        return {"any"}
    if "$ref" in schema:
        return _described(components[schema["$ref"].split("/")[-1]], components, depth + 1)
    parts = schema.get("oneOf") or schema.get("anyOf") or schema.get("allOf")
    if parts:
        return set().union(*(_described(part, components, depth + 1) for part in parts))
    if schema.get("type") == "array":
        return {"array"}
    fields = schema.get("properties", {})
    if fields.get("results", {}).get("type") == "array":
        return {"page" if "count" in fields else "results"}
    if "type" not in schema and not fields:
        return {"any"}
    return {"object" if schema.get("type", "object") == "object" else "scalar"}


def _success(operation, components):
    kinds = set()
    for status, response in operation["responses"].items():
        if not status.startswith("2"):
            continue
        content = response.get("content")
        if not content:
            # A described 200 with no body, or an empty body the description names.
            kinds.add("empty")
        else:
            kinds |= _described(content.get("application/json", {}).get("schema"), components)
            if "empty body" in response.get("description", ""):
                kinds.add("empty")
    return kinds


def _plain(path):
    """The document renames `{pk}` to `{id}`, so parameters are compared by position."""
    return re.sub(r"\{[^}]*\}", "{}", path)


def _operations():
    generator = SchemaGenerator()
    document = generator.get_schema(request=None, public=True)
    generator._initialise_endpoints()
    described = {(_plain(path), method): operation for path, item in document["paths"].items() for method, operation in item.items()}
    for path, _regex, method, callback in generator.endpoints:
        operation = described.get((_plain(path), method.lower()))
        view = callback.cls
        handler = getattr(view, (getattr(callback, "actions", None) or {}).get(method.lower(), method.lower()), None)
        if operation and handler:
            yield f"{method} {path}", view, answer_kinds(view, handler), _success(operation, document["components"]["schemas"])


def test_the_description_names_the_kind_of_answer_every_view_gives():
    rows = list(_operations())
    readable = [row for row in rows if row[2]]
    # A handler the reader cannot follow is not checked at all. On 2026-12-24 it read 1,817 of 3,005; a fall must be noticed.
    assert len(readable) >= READABLE_SHARE * len(rows), f"only {len(readable)} of {len(rows)} views can be read"
    # `ReportSerializer(row).data` reads as one object; whether that object holds `results` only the description tells.
    listed = {"page", "results"}
    wrong = [
        f"{key} ({view.__module__}.{view.__name__}): returns {sorted(real)}, described as {sorted(described)}"
        for key, view, real, described in readable
        if "any" not in described and real - described - ({"object"} if described & listed else set()) and key not in REVIEWED
    ]
    assert not wrong, "\n" + "\n".join(wrong)


@pytest.mark.parametrize("source,kinds", [
    ("None", {"empty"}),
    ("RowSerializer(rows, many=True).data", {"array"}),
    ("RowSerializer(row).data", {"object"}),
    ("{'count': 1, 'results': []}", {"page"}),
    ("{'results': []}", {"results"}),
    ("[row.pk for row in rows]", {"array"}),
    ("RowSerializer(row).data if row else None", {"object", "empty"}),
    ("build(row)", set()),
])
def test_reads_a_response_body(source, kinds):
    assert body_kinds(ast.parse(source, mode="eval").body, {}) == kinds
