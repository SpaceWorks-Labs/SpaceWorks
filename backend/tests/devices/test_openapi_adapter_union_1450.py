import pytest
from django.urls import reverse
from drf_spectacular.generators import SchemaGenerator

from apps.devices.openapi_adapter import openapi
from apps.devices.services_adapter_status import EVENT_VALUE


EVENT_VALUE_SCHEMA = {
    "oneOf": [
        {"type": "string", "maxLength": 512},
        {"type": "number", "minimum": -1000000000, "maximum": 1000000000},
        {"type": "boolean"},
        {"type": "object", "maxProperties": 20},
    ],
}


def test_event_value_gets_one_typed_branch_per_kind():
    assert openapi(EVENT_VALUE) == EVENT_VALUE_SCHEMA
    assert EVENT_VALUE["type"] == ["string", "number", "boolean", "object"]


def test_single_kind_nullable_keeps_type_and_constraints():
    assert openapi({"type": ["string", "null"], "maxLength": 512}) == {
        "type": "string", "maxLength": 512, "nullable": True,
    }


def test_multi_kind_nullable_keeps_nullable_on_the_outer_schema():
    assert openapi({"type": ["array", "boolean", "null"], "items": {"type": ["integer", "null"]}}) == {
        "oneOf": [
            {"type": "array", "items": {"type": "integer", "nullable": True}},
            {"type": "boolean"},
        ],
        "nullable": True,
    }


@pytest.mark.django_db
def test_generated_events_schema_types_the_values_under_data():
    schema = SchemaGenerator().get_schema(public=True)
    path = reverse("devices:device-adapter-events")
    body = schema["paths"][path]["post"]["requestBody"]["content"]["application/json"]["schema"]
    values = body["properties"]["events"]["items"]["properties"]["data"]["additionalProperties"]

    assert values == EVENT_VALUE_SCHEMA
