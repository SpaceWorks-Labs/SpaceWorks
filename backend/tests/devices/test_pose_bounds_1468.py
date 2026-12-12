"""Decision 1468: calibration poses are bounded, flat maps of JSON scalars."""
from uuid import uuid4

import pytest
from django.urls import reverse
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator

from apps.devices.models import AdapterCommand, AdapterEvent
from tests.devices.adapter_named_mfin import call
from tests.shelf_pointer.pointer_case import pointer_case

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def pointer():
    return pointer_case("pose-bounds")


def _position_event(pointer, pose):
    return {
        "operation_id": str(uuid4()),
        "binding_id": pointer["pointer_binding"],
        "type": "calibration.position",
        "observed_at": int(timezone.now().timestamp()),
        "data": {"session_id": str(uuid4()), "pose": pose},
    }


@pytest.mark.parametrize(("pose", "detail", "error"), [
    pytest.param({f"axis_{i}": i for i in range(21)}, "event", "$.data.pose: too many fields", id="21-keys"),
    pytest.param({"pan": {"degrees": 1}}, "event data", "$.pose.pan: expected string/number/boolean/null",
                 id="nested-object"),
    pytest.param({"pan": [1]}, "event data", "$.pose.pan: expected string/number/boolean/null", id="array"),
    pytest.param({"label": "x" * 513}, "event data", "$.pose.label: wrong length", id="513-characters"),
    pytest.param({"pan": -10**9 - 1}, "event data", "$.pose.pan: below minimum", id="below-minimum"),
    pytest.param({"pan": 10**9 + 1}, "event data", "$.pose.pan: above maximum", id="above-maximum"),
])
def test_signed_calibration_position_refuses_out_of_bounds_poses(pointer, pose, detail, error):
    event = _position_event(pointer, pose)
    response = call(pointer, "devices:device-adapter-events", body={"events": [event]})

    assert response.status_code == 400
    assert response.json() == {
        "code": "invalid_payload",
        "detail": f"The {detail} does not match the contract.",
        "errors": [error],
    }
    assert not AdapterEvent.objects.filter(device=pointer["device"]).exists()


def test_signed_calibration_position_stores_twenty_scalar_fields(pointer):
    pose = {**{f"axis_{i}": i for i in range(15)},
            "pan": -10**9, "tilt": 10**9, "label": "x" * 512, "active": False, "offset": None}
    event = _position_event(pointer, pose)
    response = call(pointer, "devices:device-adapter-events", body={"events": [event]})

    assert response.status_code == 200
    assert response.json() == {"results": [{"operation_id": event["operation_id"], "result": "stored"}]}
    assert AdapterEvent.objects.get(device=pointer["device"], operation_id=event["operation_id"]).data == event["data"]


def test_aim_command_refuses_a_nested_pose(pointer):
    url = reverse("devices:admin-adapter-binding-command", args=[pointer["pointer_binding"]])
    response = pointer["client"].post(url, {
        "capability": "locate.calibrate", "command": "aim", "params": {"pose": {"pan": {"degrees": 1}}},
    }, format="json")

    assert response.status_code == 400
    assert response.json() == {
        "code": "invalid_payload",
        "detail": "The command params does not match the contract.",
        "errors": ["$.pose.pan: expected string/number/boolean/null"],
    }
    assert not AdapterCommand.objects.filter(binding_id=pointer["pointer_binding"]).exists()


def test_generated_events_openapi_documents_the_pose_bounds():
    path = reverse("devices:device-adapter-events")
    schema = SchemaGenerator().get_schema(public=True)
    body = schema["paths"][path]["post"]["requestBody"]["content"]["application/json"]["schema"]
    data = body["properties"]["events"]["items"]["properties"]["data"]

    assert data["properties"]["pose"] == {
        "type": "object",
        "maxProperties": 20,
        "additionalProperties": {
            "nullable": True,
            "oneOf": [
                {"type": "string", "maxLength": 512},
                {"type": "number", "minimum": -1000000000, "maximum": 1000000000},
                {"type": "boolean"},
            ],
        },
    }
