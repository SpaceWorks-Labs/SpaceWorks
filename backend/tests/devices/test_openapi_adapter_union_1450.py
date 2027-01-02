from uuid import UUID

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


@pytest.mark.django_db
def test_config_and_kiosk_acknowledgements_declare_changed_intent_conflicts():
    schema = SchemaGenerator().get_schema(public=True)
    paths = schema["paths"]
    config = paths[reverse("devices:device-adapter-config-ack")]["post"]
    assert "operation_conflict" in config["responses"]["409"]["description"]
    assert "code" in schema["components"]["schemas"]["DeviceReportError"]["required"]

    operations = [config]
    for action, success in (("issue", "201"), ("return", "200")):
        path = reverse(f"devices:device-adapter-kiosk-{action}", args=["a" * 32]).replace("a" * 32, "{sid}")
        operation = paths[path]["post"]
        assert {status for status in operation["responses"] if status.startswith("2")} == {success}
        assert "operation_conflict" in operation["responses"]["409"]["description"]
        assert "evidence_id" in operation["description"]
        operations.append(operation)
    for operation in operations:
        assert operation["responses"]["409"]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/DeviceReportError",
        }


@pytest.mark.django_db
def test_signed_adapter_conflict_schemas_include_the_error_code():
    from apps.devices.route_registry import DEVICE_ROUTES

    paths = SchemaGenerator().get_schema(public=True)["paths"]
    ident = UUID(int=1)
    for (route, method) in DEVICE_ROUTES:
        if not route.startswith("devices:device-adapter-"):
            continue
        kwargs = {"sid": "a" * 32} if route.rsplit("-", 1)[-1] in ("end", "scan", "evidence", "issue", "return") else {}
        if route in {f"devices:device-adapter-{action}" for action in (
            "command-ack", "session-stop", "job-ack", "job-progress", "job-report", "job-file", "artifact-complete",
        )}:
            kwargs = {"pk": 1 if route.endswith("session-stop") else ident}
        if "-media-" in route:
            kwargs = {"watch_id": ident}
        path = reverse(route, kwargs=kwargs)
        for field, value in kwargs.items():
            path = path.replace(f"/{value}", f"/{{{field}}}", 1)
        if path not in paths and "{pk}" in path:
            path = path.replace("{pk}", "{id}")
        operation = paths[path][method.lower()]
        assert operation["responses"]["409"]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/DeviceReportError",
        }


@pytest.mark.django_db
def test_offline_and_usage_success_schemas_declare_duplicate():
    paths = SchemaGenerator().get_schema(public=True)["paths"]
    for route, expected in (
        ("offline-decisions", ["stored", "duplicate", "rejected"]), ("usage", ["stored", "duplicate"]),
    ):
        operation = paths[reverse(f"devices:device-adapter-{route}")]["post"]
        schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
        fields = schema["properties"]
        if route == "offline-decisions":
            fields = fields["results"]["items"]["properties"]
        assert fields["result"]["enum"] == expected
