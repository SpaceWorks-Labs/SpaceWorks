"""Check an answer against the response serializer the API documents, with unknown fields forbidden.

The fixtures beside this file are the same JSON the web tests feed their screens. A backend test proves each one here,
so a screen can no longer be tested against an answer the server never gives (api-contract, "A lasting check").
"""
import json
from pathlib import Path

from django.core.serializers.json import DjangoJSONEncoder
from drf_spectacular.openapi import AutoSchema
from drf_spectacular.plumbing import ComponentRegistry
from jsonschema import Draft7Validator
from rest_framework.views import APIView

from tests.levels.schema_tools import _inline

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def as_json(answer):
    """The answer as a client receives it."""
    return json.loads(json.dumps(answer, cls=DjangoJSONEncoder))


def _closed(node):
    if isinstance(node, list):
        return [_closed(item) for item in node]
    if not isinstance(node, dict):
        return node
    closed = {key: _closed(value) for key, value in node.items()}
    if isinstance(closed.get("properties"), dict) and "additionalProperties" not in closed:
        closed["additionalProperties"] = False
    return closed


def response_schema(serializer):
    auto = AutoSchema()
    auto.registry, auto.path, auto.method, auto.view = ComponentRegistry(), "/", "GET", APIView()
    auto.view.request = None
    component = auto.resolve_serializer(serializer, "response")
    names = {item.name: item.schema for item in auto.registry._components.values()}
    return _closed(_inline(component.ref, names))


def answer_problems(serializer, answer):
    """Why the answer breaks its documented shape; [] when it matches it exactly."""
    schema = response_schema(serializer)
    errors = sorted(Draft7Validator(schema).iter_errors(as_json(answer)), key=lambda e: list(map(str, e.absolute_path)))
    return [f"{'/'.join(map(str, error.absolute_path)) or '<root>'}: {error.message[:200]}" for error in errors]
