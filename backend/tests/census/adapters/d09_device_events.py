"""The signed device event decoder applies the envelope and the capability schema."""
import pytest


def assert_event_value_outcomes(operation):
    # 1290 sweep: exercise every documented oneOf kind against the real event-item decoder; backend/apps/devices/openapi_adapter.py:52-58 and backend/apps/devices/services_adapter_status.py:28-33,105
    from copy import deepcopy
    from jsonschema import Draft7Validator
    from apps.devices.openapi_adapter import openapi
    from apps.devices.adapters.caps.locate_calibrate import POSE
    from apps.devices.adapters.registry import CAPABILITIES, event_schema
    from apps.devices.services_adapter_core import check
    from apps.devices.services_adapter_status import EVENT_ITEM
    from tests.census.adapters.d01_json_schema import assert_finite, documented_body, sample

    document = documented_body(operation)
    event = document["properties"]["events"]["items"]
    value_schema = event["properties"]["data"]["additionalProperties"]
    branches = sorted(branch["type"] for branch in value_schema["oneOf"])
    assert branches == ["boolean", "number", "object", "string"]
    validator = Draft7Validator(document)
    bounded_object = {f"k{index}": index for index in range(20)}
    accepted_values = ("x" * 512, -10**9, 10**9, True, False, {}, bounded_object)
    refused_values = (("x" * 513, "wrong length"), (-10**9 - 1, "below minimum"),
                      (10**9 + 1, "above maximum"), ({**bounded_object, "extra": 20}, "too many fields"),
                      ([], "expected string/number/boolean/object"), (None, "expected string/number/boolean/object"))
    for value in accepted_values:
        item = {**sample(event), "data": {"value": value}}
        assert validator.is_valid({"events": [item]}) is True
        assert check(EVENT_ITEM, item, label="event") == item
    for value, reason in refused_values:
        item = {**sample(event), "data": {"value": value}}
        assert validator.is_valid({"events": [item]}) is False
        assert_event_refusal(EVENT_ITEM, item, "event", f"$.data.value: {reason}")

    # 1290 sweep: check every registered event kind and the exact pose value domain; backend/apps/devices/adapters/registry.py:32-36, backend/apps/devices/adapters/caps/locate_calibrate.py:5-19
    assert event["properties"]["data"]["properties"] == {"pose": openapi(POSE)}
    for capability, contract in CAPABILITIES.items():
        for kind, schema in contract.events.items():
            assert event_schema(sorted(CAPABILITIES), kind) == (capability, schema)
            effective = deepcopy(document)
            effective["properties"]["events"]["items"]["properties"]["data"] = openapi(schema)
            assert_finite(operation, effective)
            payload = sample(schema)
            item = {**sample(event), "type": kind, "data": payload}
            assert validator.is_valid({"events": [item]}) is True
            assert check(EVENT_ITEM, item, label="event") == item
            assert check(schema, payload, label="event data") == payload
            for key in schema.get("required", ()):
                incomplete = {name: value for name, value in payload.items() if name != key}
                assert_event_refusal(schema, incomplete, "event data", f"$.{key}: required")
            assert_event_refusal(schema, {**payload, "unexpected": 0}, "event data", "$.unexpected: unknown field")
    pose_schema = CAPABILITIES["locate.calibrate"].events["calibration.position"]
    payload = sample(pose_schema)
    for pose in ({}, bounded_object, {"text": "x" * 512, "min": -10**9, "max": 10**9, "flag": True, "unset": None}):
        data = {**payload, "pose": pose}
        assert check(pose_schema, data, label="event data") == data
    for pose, reason in (({**bounded_object, "extra": 0}, "$.pose: too many fields"),
                         ({"x": {}}, "$.pose.x: expected string/number/boolean/null"),
                         ({"x": []}, "$.pose.x: expected string/number/boolean/null"),
                         ({"x": "x" * 513}, "$.pose.x: wrong length"),
                         ({"x": -10**9 - 1}, "$.pose.x: below minimum"),
                         ({"x": 10**9 + 1}, "$.pose.x: above maximum")):
        assert_event_refusal(pose_schema, {**payload, "pose": pose}, "event data", reason)


def assert_event_refusal(schema, value, label, error):
    # 1290 sweep: pin the field path in the typed refusal; backend/apps/devices/services_adapter_core.py:29-35
    from apps.devices.services_adapter_core import AdapterError, check

    with pytest.raises(AdapterError) as failure:
        check(schema, value, label=label)
    assert (failure.value.status_code, failure.value.detail["code"], failure.value.detail["errors"]) == (
        400, "invalid_payload", [error])
