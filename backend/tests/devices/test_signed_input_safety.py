"""Database-free storage checks at the registered device routes' input boundaries."""
import json
from time import time
from uuid import uuid4

import pytest
from django.urls import resolve, reverse
from django.urls.converters import IntConverter, StringConverter, UUIDConverter
from rest_framework import serializers
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.devices import adapter_access, permissions, services_adapter_kiosk, views_integrations
from apps.devices.adapters.caps import (access_authorize, artifact_upload, checkout_kiosk, config_push, job_dispatch,
                                        media_snapshot, media_stream, session, usage_log)
from apps.devices.adapters.caps.access_cache import OFFLINE_DECISION
from apps.devices.adapters.hello import HELLO
from apps.devices.adapters.registry import CAPABILITIES
from apps.devices.adapters.schema import _errors as native_schema_errors, errors as schema_errors
from apps.devices.input_safety import JSON_TEXT_LIMIT
from apps.devices.openapi_adapter import REQUESTS
from apps.devices.principal import DevicePrincipal
from apps.devices.report_replay import SIGNED_ROUTE_ORDER
from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from apps.devices.serializers_commands import AckSerializer
from apps.devices.serializers_identity import ChallengeRequestSerializer, CompleteRequestSerializer
from apps.devices.serializers_integrations import HeartbeatSerializer, JobReportSerializer
from apps.devices.serializers_labels import LabelResultSerializer
from apps.devices.serializers_printers import ResultSerializer, StrictSerializer, TelemetrySerializer
from apps.devices.services_adapter_commands import ACK as COMMAND_ACK
from apps.devices.services_adapter_offline import OFFLINE_STORAGE
from apps.devices.services_adapter_status import EVENTS_BODY, EVENT_ITEM, STATUS_STORAGE
from apps.devices.urls import urlpatterns
from apps.makerspaces.guards import feature_off, module_off

DRF_BODIES = {
    "heartbeat": HeartbeatSerializer,
    "command-lease": StrictSerializer,
    "command-ack": AckSerializer,
    "printer-job-telemetry": TelemetrySerializer,
    "printer-job-result": ResultSerializer,
    "label-command-result": LabelResultSerializer,
    "integration-job-report": JobReportSerializer,
    "enrollment-challenge": ChallengeRequestSerializer,
    "enrollment-complete": CompleteRequestSerializer,
}
ADAPTER_BODIES = {
    "hello": "hello", "status": "status", "events": "events", "command-ack": "command_ack", "access": "access",
    "session-start": "session_start", "session-stop": "session_stop", "usage": "usage", "job-ack": "job_ack",
    "job-progress": "job_progress", "job-report": "job_report", "kiosk-start": "kiosk_start", "kiosk-scan": "kiosk_scan",
    "kiosk-evidence": "kiosk_evidence", "kiosk-issue": "kiosk_issue", "kiosk-return": "kiosk_return",
    "media-signal": "signal", "media-snapshot": "frame", "media-recording": "recording",
    "artifact-request": "artifact", "offline-decisions": "offline", "config-ack": "config_ack",
}
ADAPTER_SCHEMAS = {
    "hello": HELLO, "status": STATUS_STORAGE, "events": EVENTS_BODY, "command-ack": COMMAND_ACK,
    "access": access_authorize.REQUEST, "session-start": session.START, "session-stop": session.STOP,
    "usage": usage_log.LOG, "job-ack": job_dispatch.ACK, "job-progress": job_dispatch.PROGRESS,
    "job-report": job_dispatch.REPORT, "kiosk-start": checkout_kiosk.SESSION_START, "kiosk-scan": checkout_kiosk.SCAN,
    "kiosk-evidence": checkout_kiosk.EVIDENCE, "kiosk-issue": checkout_kiosk.ISSUE, "kiosk-return": checkout_kiosk.RETURN,
    "media-signal": media_stream.SIGNAL, "media-snapshot": media_snapshot.FRAME, "media-recording": media_stream.RECORDING,
    "artifact-request": artifact_upload.REQUEST, "offline-decisions": OFFLINE_STORAGE, "config-ack": config_push.ACK,
}
ADAPTER_OPTIONAL_BODIES = ("command-lease", "job-lease", "artifact-complete")
QUERY_FIELDS = {"access-cache": "binding_id", "time": "nonce", "media-signal": "after"}
KIOSK_PATHS = {
    "kiosk-end": ("DELETE", {}),
    "kiosk-scan": ("POST", {"qr_payload": "test-qr"}),
    "kiosk-evidence": ("POST", {"evidence_type": "issue", "content_type": "image/jpeg"}),
    "kiosk-issue": ("POST", {"qr_payload": "test-qr", "evidence_id": 1}),
    "kiosk-return": ("POST", {"qr_payload": "test-qr", "evidence_id": 1, "remark": "Returned"}),
}
SIGNED_ROUTES = sorted(key for key, route in DEVICE_ROUTES.items() if route.auth_mode == DEVICE_SIGNATURE)


def adapter_route(name):
    return f"devices:device-adapter-{name}"


def test_string_input_census_covers_the_signed_route_registry():
    bodyless = {
        (adapter_route("bindings"), "GET"), (adapter_route("job-file"), "GET"), (adapter_route("config"), "GET"),
        ("devices:device-integration-queue", "GET"), ("devices:device-label-command-content", "GET"),
    }
    covered = bodyless | {(f"devices:device-{name}", "POST") for name in DRF_BODIES if not name.startswith("enrollment-")}
    covered |= {(adapter_route(name), "POST") for name in ADAPTER_BODIES}
    covered |= {(adapter_route(name), "POST") for name in ADAPTER_OPTIONAL_BODIES}
    covered |= {(adapter_route(name), "GET") for name in QUERY_FIELDS}
    covered |= {(adapter_route(name), verb) for name, (verb, _) in KIOSK_PATHS.items()}
    assert len(covered) == 41
    assert covered == set(SIGNED_ROUTES)
    assert {(f"devices:device-{name}", method) for name, method in SIGNED_ROUTE_ORDER} == covered
    assert all(all(row) for row in SIGNED_ROUTE_ORDER.values())
    assert set(ADAPTER_BODIES.values()) == set(REQUESTS)
    assert set(ADAPTER_SCHEMAS) == set(ADAPTER_BODIES)
    body_tested = {(case.values[0], "POST") for case in _input_cases()}
    body_tested.update(key for key in SIGNED_ROUTES if key[1] in ("GET", "DELETE"))
    assert covered == body_tested.intersection(SIGNED_ROUTES)


def _schema_strings(schema, path=()):
    if schema.get("type") == "string":
        yield path
    for choice in schema.get("oneOf", ()):
        yield from _schema_strings(choice, path)
    for key, child in schema.get("properties", {}).items():
        yield from _schema_strings(child, (*path, key))
    if "items" in schema:
        yield from _schema_strings(schema["items"], (*path, 0))
    if isinstance(extra := schema.get("additionalProperties"), dict):
        yield from _schema_strings(extra, (*path, "extra"))


def _serializer_strings(field, path=()):
    # DRF also accepts string encodings for these wire types, so exercise their raw values.
    if isinstance(field, (serializers.CharField, serializers.ChoiceField, serializers.UUIDField,
                          serializers.IntegerField, serializers.DecimalField, serializers.BooleanField)):
        yield path
    elif isinstance(field, serializers.Serializer):
        for key, child in field.fields.items():
            yield from _serializer_strings(child, (*path, key))
    elif isinstance(field, (serializers.ListSerializer, serializers.ListField)):
        yield from _serializer_strings(field.child, (*path, 0))


def _body(path, value):
    for key in reversed(path):
        value = [value] if key == 0 else {key: value}
    return value


def _path_name(path):
    return "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in path)


def _adapter_schema(route, method="POST"):
    return ADAPTER_SCHEMAS.get(route.removeprefix(adapter_route("")), {}) if method == "POST" else {}


def _bounded_schema_fields(schema, path=()):
    if schema.get("type") == "string" and "maxLength" in schema:
        yield path, schema["maxLength"]
    for key, child in schema.get("properties", {}).items():
        yield from _bounded_schema_fields(child, (*path, key))
    if "items" in schema:
        yield from _bounded_schema_fields(schema["items"], (*path, 0))


def _ordered_drf_details(detail):
    if isinstance(detail, dict):
        return "object", [(name, _ordered_drf_details(child)) for name, child in detail.items()]
    if isinstance(detail, list):
        return "array", [_ordered_drf_details(child) for child in detail]
    return str(detail), detail.code


def _offline_decision(**fields):
    return {"binding_id": str(uuid4()), "operation_id": str(uuid4()), "allowed": False,
            "decided_at": int(time()), **fields}


def _adapter_diagnostics(label, errors):
    return {"code": "invalid_payload", "detail": f"The {label} does not match the contract.", "errors": errors[:10]}


DRF_LENGTH_FIELDS = {
    "command-ack": (("lease_token",), 128),
    "label-command-result": (("operation_id",), JSON_TEXT_LIMIT),
}
ADAPTER_DIAGNOSTIC_LABELS = {
    "access": "access request", "events": "events body", "status": "status report", "kiosk-start": "kiosk session",
    "media-signal": "signal", "media-snapshot": "frame", "media-recording": "recording", "usage": "usage log",
}


@pytest.mark.parametrize("route,method", SIGNED_ROUTES)
def test_class_s_preserves_normal_validator_diagnostics(call_device_route, settings, route, method):
    action = route.removeprefix("devices:device-")
    serializer = DRF_BODIES.get(action) if method == "POST" else None
    if serializer is not None:
        default = (("extra",), JSON_TEXT_LIMIT) if action == "command-lease" else (("external_job_id",), 120)
        path, limit = DRF_LENGTH_FIELDS.get(action, default)
        body = _body(path, "x" * (limit + 1))
        if action == "heartbeat":
            settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "LIST_SERIALIZER_ERRORS_AS_DICT": False}
            body = {"status_snapshot": {
                "schema_version": 1, "observed_at": 1, "state": "idle",
                "spools": [{"slot": 0}, {"slot": 1, "material": "x" * 25}, 5],
                "temperatures": {"nozzle": "warm"},
            }}
        expected = serializer(data=body).validation_errors(body)
        if action == "heartbeat":
            assert isinstance(expected["status_snapshot"]["spools"], list)
        if limit == JSON_TEXT_LIMIT:
            # The opaque UUID and the unexpected command-lease field have no declared text bound.
            field = path[0]
            with pytest.raises(serializers.ValidationError) as error:
                serializers.CharField(max_length=limit).run_validation(body[field])
            existing = expected[field]
            expected[field] = [*(existing if isinstance(existing, list) else [existing]), *error.value.detail]
        reply = call_device_route(route, method=method, body=body)
        assert (reply.status_code, _ordered_drf_details(reply.data)) == (400, _ordered_drf_details(expected))
        assert json.loads(reply.render().content) == json.loads(json.dumps(expected))
    else:
        schema = _adapter_schema(route, method)
        adapter_action = action.removeprefix("adapter-")
        label = ADAPTER_DIAGNOSTIC_LABELS.get(adapter_action, adapter_action.replace("-", " ")) if schema else "body"
        # Unaddressable status items are skipped. Use unsafe text to exercise the early guard.
        if adapter_action == "status":
            reply = call_device_route(route, body={"items": [{"binding_id": "bad\x00"}]})
            expected = _adapter_diagnostics("status report", ["$.items[0].binding_id: null_characters_not_allowed"])
            assert (reply.status_code, json.loads(reply.render().content)) == (400, expected)
            return
        if adapter_action == "events":
            label, schema = "event", EVENT_ITEM
        # Bodyless routes and contracts with no bounded string still run Class S on a supplied body.
        path, limit = next(_bounded_schema_fields(schema), (("extra",), JSON_TEXT_LIMIT))
        body = _body(path, "x" * (limit + 1))
        if adapter_action == "offline-decisions":
            item = _offline_decision(reason="x" * 49)
            body = {"decisions": [_offline_decision(binding_id=item["binding_id"]), item]}
            label, problems = "offline decision", list(native_schema_errors(OFFLINE_DECISION, item, "$"))
        else:
            if adapter_action == "access" and method == "POST":
                body = {"binding_id": str(uuid4()), "credential": {"type": "unknown", "value": "x" * 257}}
            problems = list(native_schema_errors(schema, body, "$"))
            if limit == JSON_TEXT_LIMIT:
                problems.append(f"${_path_name(path)}: wrong length")
        if adapter_action == "events":
            body = {"events": [body]}
        reply = call_device_route(route, method=method, body=body)
        assert (reply.status_code, json.loads(reply.render().content)) == (400, _adapter_diagnostics(label, problems))


def test_typed_event_length_rejection_preserves_item_errors(call_device_route):
    body = {"events": [{"type": "adapter.note", "data": {"message": "x" * 201}}]}
    expected = _adapter_diagnostics("event", ["$.operation_id: required", "$.observed_at: required"])
    reply = call_device_route(adapter_route("events"), body=body)
    assert (reply.status_code, json.loads(reply.render().content)) == (400, expected)


def test_typed_event_length_rejection_preserves_errors_in_earlier_items(call_device_route):
    body = {"events": [{"type": "adapter.note", "operation_id": str(uuid4()), "observed_at": 1, "data": data}
                       for data in ({}, {"message": "x" * 201})]}
    expected = _adapter_diagnostics("event data", ["$.message: required"])
    reply = call_device_route(adapter_route("events"), body=body)
    assert (reply.status_code, json.loads(reply.render().content)) == (400, expected)


def _input_cases():
    for name, serializer in DRF_BODIES.items():
        for path in list(_serializer_strings(serializer())) or [("extra", 0, "nested")]:
            yield pytest.param(f"devices:device-{name}", path, None, True, id=f"{name}{_path_name(path)}")
    for name, contract in ADAPTER_BODIES.items():
        for path in list(_schema_strings(REQUESTS[contract]["application/json"])) or [("extra", 0, "nested")]:
            yield pytest.param(adapter_route(name), path, None, False, id=f"adapter-{name}{_path_name(path)}")
    for name in ADAPTER_OPTIONAL_BODIES:
        yield pytest.param(adapter_route(name), ("extra", 0, "nested"), None, False, id=f"adapter-{name}-supplied")
    for capability in CAPABILITIES.values():
        for event, schema in capability.events.items():
            for path in _schema_strings(schema):
                yield pytest.param(adapter_route("events"), ("events", 0, "data", *path), event, False,
                                   id=f"adapter-events-{event}{_path_name(path)}")


@pytest.fixture
def call_device_route(monkeypatch):
    # Bypass transport and feature lookups only. pytest's DB blocker catches any later domain query.
    monkeypatch.setattr(permissions, "require_module", lambda *args: None)
    monkeypatch.setattr(adapter_access, "adapters_enabled", lambda *args: True)
    monkeypatch.setattr(services_adapter_kiosk, "_space", lambda *_: None)
    monkeypatch.setattr(views_integrations, "require_integrations", lambda *args: None)
    monkeypatch.setattr(APIView, "get_throttles", lambda self: [])

    def call(name, *, method="POST", body=None, query=None, sid=None, principal=None, target=None):
        route = DEVICE_ROUTES[name, method]
        pattern = next(pattern for pattern in urlpatterns if f"devices:{pattern.name}" == name)
        values = {IntConverter: 1, UUIDConverter: uuid4(), StringConverter: "a" * 32}
        args = {key: target if target is not None else values[type(converter)]
                for key, converter in pattern.pattern.converters.items()}
        url = reverse(name, kwargs=args)
        match = resolve(url)
        raw = b""
        if method == "POST" or body is not None:
            raw = json.dumps({} if body is None else body).encode("ascii")
        request = APIRequestFactory().generic(method, url, raw, content_type="application/json")
        request.resolver_match = match
        if route.auth_mode == DEVICE_SIGNATURE:
            force_authenticate(request, user=principal or DevicePrincipal(uuid4(), 1, sorted(route.kinds)[0], 1, "Census"))
        if query is not None:
            request.GET = query
        if sid is not None:
            match.kwargs["sid"] = sid
        return match.func(request, **match.kwargs)

    return call


@pytest.mark.parametrize("name,method", SIGNED_ROUTES)
def test_signed_routes_preserve_head_validation_order_with_main_gate_off(call_device_route, monkeypatch, name, method):
    def disabled_module(_space, key):
        raise module_off(key)

    def disabled_integration(_space):
        raise feature_off("machines.integrations")

    monkeypatch.setattr(permissions, "require_module", disabled_module)
    monkeypatch.setattr(adapter_access, "adapters_enabled", lambda *args: False)
    monkeypatch.setattr(views_integrations, "require_integrations", disabled_integration)
    route = DEVICE_ROUTES[name, method]
    code = "module_disabled" if route.modules else (
        "feature_disabled" if route.action.startswith("integrations.") else "not_found")
    response = call_device_route(name, method=method, body={"field": "bad\x00"}, query={"nonce": "bad\x00"})
    action = name.removeprefix("devices:device-")
    # 4b226822e views_adapter_base.py:10-14 delegates to the handlers, including
    # services_adapter_status.py:49-55, services_adapter_jobs.py:91-98,122-123,174-175,
    # services_adapter_recording.py:70-78 and views_adapter_media.py:38-43.
    # For batch routes this probe exercises the envelope only.
    body_first = method == "POST" and action.startswith("adapter-") and action.removeprefix("adapter-") in ADAPTER_BODIES
    expected = (400, "invalid_payload") if body_first or action == "adapter-access-cache" else (404, code)
    assert (response.status_code, response.data["code"]) == expected


@pytest.mark.parametrize("action,field,invalid_fields", [
    pytest.param("events", "events", {"operation_id": "x" * 37}, id="event-operation-id"),
    pytest.param("events", "events", {"data": {"message": "x" * 201}}, id="typed-event-data"),
    pytest.param("offline-decisions", "decisions", {"reason": "x" * 49}, id="offline-reason"),
    pytest.param("offline-decisions", "decisions", {"digest": "x" * 65}, id="offline-digest"),
])
def test_signed_batch_validation_straddles_the_integration_gate(call_device_route, monkeypatch, action, field, invalid_fields):
    # 4b226822e services_adapter_status.py:96-113 and services_adapter_offline.py:146-154
    # check the envelope, enter adapter_device (adapter_access.py:62-64), then validate items.
    item = ({"operation_id": str(uuid4()), "type": "adapter.note", "observed_at": 1, "data": {"message": "ok"}}
            if action == "events" else _offline_decision())
    route = adapter_route(action)
    monkeypatch.setattr(adapter_access, "adapters_enabled", lambda *args: False)
    invalid_envelope = call_device_route(route, body={field: [None]})
    assert (invalid_envelope.status_code, invalid_envelope.data["code"]) == (400, "invalid_payload")
    body = {field: [{**item, **invalid_fields}]}
    disabled = call_device_route(route, body=body)
    assert (disabled.status_code, disabled.data["code"]) == (404, "not_found")
    monkeypatch.setattr(adapter_access, "adapters_enabled", lambda *args: True)
    invalid_item = call_device_route(route, body=body)
    assert (invalid_item.status_code, invalid_item.data["code"]) == (400, "invalid_payload")


@pytest.mark.parametrize("child_off", [None, "machines.integrations.offline_cache"])
def test_access_cache_validates_binding_query_before_adapter_gate(call_device_route, monkeypatch, child_off):
    monkeypatch.setattr(adapter_access, "adapters_enabled",
                        lambda _space, child=None: child_off is not None and child != child_off)
    response = call_device_route(adapter_route("access-cache"), method="GET", query={"binding_id": "invalid"})
    # 4b226822e views_adapter_media.py:38-43 validates the query before services_adapter_offline.py:104-108.
    assert (response.status_code, response.data.get("code"), response.data.get("detail")) == (
        400, "invalid_payload", "binding_id must be a uuid.")


def _static_child_gates():
    dynamic_and_baseline = {
        "devices", "machines", "machine_service", "qr_print_batches", "machines.integrations",
    }
    for (name, method), row in SIGNED_ROUTE_ORDER.items():
        for feature in row.features:
            if " " not in feature and feature not in dynamic_and_baseline:
                yield pytest.param(f"devices:device-{name}", method, feature, id=f"{name}-{method}-{feature}")


@pytest.mark.parametrize("name,method,feature", list(_static_child_gates()))
def test_signed_routes_preserve_head_validation_order_with_child_gate_off(call_device_route, monkeypatch, name, method, feature):
    monkeypatch.setattr(adapter_access, "adapters_enabled", lambda _space, child=None: child != feature)
    if feature == services_adapter_kiosk.CHECKOUT_SWITCH:
        def checkout_disabled(_space):
            raise feature_off(feature)
        monkeypatch.setattr(services_adapter_kiosk, "_space", checkout_disabled)
    response = call_device_route(name, method=method, body={"field": "bad\x00"}, query={"nonce": "bad\x00"})
    action = name.removeprefix("devices:device-")
    # 4b226822e services_adapter_kiosk.py:86-92,113-144,193-198,218-237 and
    # services_adapter_offline.py:146-154 put validation ahead of their child switches.
    body_first = method == "POST" and action.removeprefix("adapter-") in ADAPTER_BODIES
    checkout_end = action == "adapter-kiosk-end" and feature == services_adapter_kiosk.CHECKOUT_SWITCH
    expected = (
        (400, "invalid_payload") if body_first or checkout_end or action == "adapter-access-cache"
        else (404, "not_found")
    )
    assert (response.status_code, response.data["code"]) == expected


_ADAPTER_BODY_FIRST = {
    "adapter-access", "adapter-artifact-request", "adapter-command-ack", "adapter-config-ack",
    "adapter-events", "adapter-job-ack", "adapter-job-report", "adapter-kiosk-evidence",
    "adapter-kiosk-issue", "adapter-kiosk-return", "adapter-kiosk-scan", "adapter-kiosk-start",
    "adapter-media-recording", "adapter-media-signal", "adapter-media-snapshot", "adapter-offline-decisions",
    "adapter-session-start", "adapter-usage", "adapter-hello",
}
# A session stop and a job progress report need no field, so an empty body is valid and the missing target answers.
_DRF_BODY_FIRST = {
    "command-ack", "printer-job-telemetry", "printer-job-result", "label-command-result", "integration-job-report",
}


def _assert_drf_field_refusal(name, body, response):
    serializer = DRF_BODIES[name]()
    errors = serializer.validation_errors({} if body is None else body)
    assert errors
    assert (response.status_code, response.data.get("code"), _ordered_drf_details(response.data)) == (
        400, None, _ordered_drf_details(errors))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("name,method", SIGNED_ROUTES)
def test_signed_routes_conceal_an_unavailable_current_device(call_device_route, name, method):
    from apps.devices.models import Device
    from tests.parity_0120.adapter_api.adapter_case import enable
    from tests.return_helpers import make_space

    space = make_space("rule-v-device-local")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"qr_print_batches"})
    enable(space)
    foreign_space = make_space("rule-v-device-foreign")
    route = DEVICE_ROUTES[name, method]
    kind = sorted(route.kinds)[0]
    foreign = Device.objects.create(makerspace=foreign_space, kind=kind, name="Foreign")
    action = name.removeprefix("devices:device-")
    body = {"adapter-status": {"items": []}, "adapter-events": {"events": []}}.get(action)
    query = {"binding_id": str(uuid4()), "nonce": "proof_nonce_1234", "after": "0"}
    status, code = (404, "not_found") if action.startswith(("adapter-", "label-")) else (403, "permission_denied")
    responses = []
    for device_id in (foreign.pk, uuid4()):
        principal = DevicePrincipal(device_id, space.pk, kind, 1, "Census")
        response = call_device_route(name, method=method, principal=principal, body=body, query=query)
        if action in _DRF_BODY_FIRST and method == "POST":
            _assert_drf_field_refusal(action, body, response)
        elif action in _ADAPTER_BODY_FIRST - {"adapter-events"} and method == "POST":
            assert (response.status_code, response.data.get("code")) == (400, "invalid_payload")
        else:
            assert (response.status_code, response.data.get("code")) == (status, code)
        responses.append(response.render().content)
    assert responses[0] == responses[1]


_ADDRESSED_ROUTES = {
    "command-ack", "printer-job-telemetry", "printer-job-result", "label-command-content", "label-command-result",
    "integration-queue", "integration-job-report", "adapter-events", "adapter-command-ack", "adapter-access",
    "adapter-session-start", "adapter-session-stop", "adapter-usage", "adapter-job-ack", "adapter-job-progress",
    "adapter-job-report", "adapter-job-file", "adapter-kiosk-start", "adapter-kiosk-end", "adapter-kiosk-scan",
    "adapter-kiosk-evidence", "adapter-kiosk-issue", "adapter-kiosk-return", "adapter-media-signal",
    "adapter-media-snapshot", "adapter-media-recording", "adapter-artifact-request", "adapter-artifact-complete",
    "adapter-access-cache", "adapter-offline-decisions", "adapter-config-ack",
}


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("name,method", [key for key in SIGNED_ROUTE_ORDER if key[0] in _ADDRESSED_ROUTES])
def test_signed_routes_match_head_validation_order_for_missing_targets(call_device_route, name, method):
    from apps.devices.models import Device
    from tests.parity_0120.adapter_api.adapter_case import enable
    from tests.return_helpers import make_space

    space = make_space("rule-v-missing-target")
    space.enabled_modules = sorted(set(space.enabled_modules) | {"qr_print_batches"})
    enable(space)
    route_name = f"devices:device-{name}"
    route = DEVICE_ROUTES[route_name, method]
    kind = "label_printer" if name.startswith("label-") else sorted(route.kinds)[0]
    device = Device.objects.create(makerspace=space, kind=kind, name="Current", status="active", key_version=1,
                                   public_key="test-key", key_fingerprint=uuid4().hex)
    binding_id, operation_id = str(uuid4()), str(uuid4())
    selector = {"binding_id": binding_id, "operation_id": operation_id}
    body = {
        "adapter-access": {"binding_id": binding_id, "credential": []},
        "adapter-session-start": {"binding_id": binding_id, "credential": []},
        "adapter-usage": selector,
        "adapter-kiosk-start": {"binding_id": binding_id, "credential": []},
        "adapter-offline-decisions": {"decisions": [{**selector, "allowed": []}]},
        "adapter-events": {"events": [{**selector, "type": "adapter.note", "data": []}]},
        "adapter-artifact-request": {**selector, "kind": "thumbnail", "size_bytes": []},
        "adapter-config-ack": {"version": 1, "outcome": []},
    }.get(name, {})
    reply = call_device_route(route_name, method=method, principal=DevicePrincipal.from_device(device),
                              body=body, query={"binding_id": binding_id})
    if name in _DRF_BODY_FIRST and method == "POST":
        _assert_drf_field_refusal(name, body, reply)
    elif name in _ADAPTER_BODY_FIRST and method == "POST":
        assert (reply.status_code, reply.data.get("code")) == (400, "invalid_payload")
    else:
        assert (reply.status_code, reply.data.get("code")) == (404, "not_found")


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("name,method", SIGNED_ROUTES)
def test_signed_routes_reject_nul_identically_for_known_and_unknown_devices(call_device_route, name, method):
    from apps.devices.models import Device
    from tests.parity_0120.adapter_api.adapter_case import enable
    from tests.return_helpers import make_space

    space = make_space("nul-device-census")
    enable(space)
    kind = sorted(DEVICE_ROUTES[name, method].kinds)[0]
    known = Device.objects.create(makerspace=space, kind=kind, name="Known", status="active", key_version=1,
                                  public_key="test-key", key_fingerprint=uuid4().hex)
    replies = [call_device_route(name, method=method, body={"probe": "bad\x00"},
                                 principal=DevicePrincipal(ident, space.pk, kind, 1, "Census"))
               for ident in (known.pk, uuid4())]
    for reply in replies:
        if name.removeprefix("devices:device-") in DRF_BODIES:
            assert (reply.status_code, [error.code for error in reply.data["probe"]]) == (
                400, ["invalid", "null_characters_not_allowed"])
        else:
            assert (reply.status_code, reply.data["code"], reply.data["errors"]) == (
                400, "invalid_payload", schema_errors(_adapter_schema(name, method), {"probe": "bad\x00"})[:10])
    assert replies[0].render().content == replies[1].render().content


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("retired", [False, True], ids=["active", "retired"])
@pytest.mark.parametrize("name,method", [
    ("command-ack", "POST"), ("artifact-complete", "POST"), ("media-signal", "GET"),
    ("media-signal", "POST"), ("media-snapshot", "POST"), ("media-recording", "POST"),
])
def test_stored_child_switches_cannot_change_nul_response(call_device_route, monkeypatch, name, method, retired):
    from datetime import timedelta

    from django.utils import timezone

    from apps.devices.models import AdapterArtifact, AdapterCommand, AdapterWatch
    from apps.machines.services import retire_machine
    from tests.parity_0120.adapter_api.adapter_case import adapter_case

    case = adapter_case("nul-stored-child", caps=(
        "status", "access.authorize", "artifact.upload", "media.stream", "media.audio",
    ))
    device, space, binding_id = case["device"], case["space"], case["binding_id"]
    now = timezone.now()
    related = {"makerspace": space, "binding_id": binding_id, "expires_at": now + timedelta(minutes=5)}
    if name == "command-ack":
        target = AdapterCommand.objects.create(
            **related, device=device, device_key_version=device.key_version, capability="access.authorize",
            command="unlock", status="leased", lease_token_digest="a" * 64, lease_expires_at=related["expires_at"])
        feature = adapter_access.ACCESS_SWITCH
    elif name == "artifact-complete":
        target = AdapterArtifact.objects.create(**related, operation_id=uuid4(), kind="log_bundle",
                                                content_type="application/gzip", size_bytes=100, object_key="log")
        feature = adapter_access.DIAGNOSTICS_SWITCH
    else:
        target = AdapterWatch.objects.create(**related, viewer=case["manager"], audio=True, record=True,
                                            audio_notice_ack=True)
        feature = adapter_access.AUDIO_SWITCH
    if retired:
        retire_machine(case["machine"], case["manager"])
    # Exercise the real stored-child gate while leaving the route's baseline on.
    monkeypatch.setattr(adapter_access, "adapters_enabled", lambda _space, child=None: child != feature)
    replies = [call_device_route(adapter_route(name), method=method, body={"probe": "bad\x00"},
                                 principal=DevicePrincipal.from_device(device), target=ident)
               for ident in (target.pk, uuid4())]
    for reply in replies:
        assert (reply.status_code, reply.data["code"], reply.data["errors"]) == (
            400, "invalid_payload", schema_errors(_adapter_schema(adapter_route(name), method), {"probe": "bad\x00"})[:10])
    assert replies[0].render().content == replies[1].render().content


BAD_TEXT = [pytest.param("\x00", "null_characters_not_allowed", id="nul"),
            pytest.param("\ud800", "surrogate_characters_not_allowed", id="surrogate")]


@pytest.mark.parametrize("bad,code", BAD_TEXT)
@pytest.mark.parametrize("route,path,event,drf", list(_input_cases()))
def test_every_device_body_string_is_checked_before_domain_queries(call_device_route, route, path, event, drf, bad, code):
    body = _body(path, f"text{bad}")
    if event is not None:
        body["events"][0]["type"] = event
    if route == adapter_route("offline-decisions"):
        item = _offline_decision(**body["decisions"][0])
        response = call_device_route(route, body={"decisions": [item]})
        expected = _adapter_diagnostics("offline decision", schema_errors(OFFLINE_DECISION, item))
        assert (response.status_code, json.loads(response.render().content)) == (400, expected)
        assert f"${_path_name(path[2:])}: {code}" in expected["errors"]
        return
    response = call_device_route(route, body=body)
    if route == "devices:device-command-lease":
        assert (response.status_code, serializers.ValidationError(response.data).get_codes()) == (
            400, {"extra": ["invalid", code]})
    elif drf:
        detail = response.data
        for part in path:
            detail = detail[part]
        assert response.status_code == 400
        assert code in [error.code for error in detail]
    elif route == adapter_route("events"):
        item = body["events"][0]
        expected = _adapter_diagnostics("event", schema_errors(EVENT_ITEM, item))
        assert (response.status_code, json.loads(response.render().content)) == (400, expected)
        assert f"${_path_name(path[2:])}: {code}" in expected["errors"]
    elif route == adapter_route("status"):
        expected = _adapter_diagnostics("status report", [f"${_path_name(path)}: {code}"])
        assert (response.status_code, json.loads(response.render().content)) == (400, expected)
    else:
        assert (response.status_code, response.data["code"], response.data["errors"]) == (
            400, "invalid_payload", schema_errors(_adapter_schema(route), body)[:10])
        assert f"${_path_name(path)}: {code}" in response.data["errors"]


@pytest.mark.parametrize("bad,code", BAD_TEXT)
@pytest.mark.parametrize("route,method", [key for key in SIGNED_ROUTES if key[1] in ("GET", "DELETE")])
def test_signed_get_and_delete_check_supplied_body_before_domain_queries(call_device_route, route, method, bad, code):
    response = call_device_route(route, method=method, body={"extra": [{"nested": f"text{bad}"}]})
    assert (response.status_code, response.data["code"], response.data["errors"]) == (
        400, "invalid_payload", [f"$.extra[0].nested: {code}"])


@pytest.mark.parametrize("bad,code", BAD_TEXT)
@pytest.mark.parametrize("action,field", QUERY_FIELDS.items())
def test_device_query_strings_are_checked_before_domain_queries(call_device_route, action, field, bad, code):
    response = call_device_route(adapter_route(action), method="GET", query={field: "abcd" + bad})
    expected = "invalid_nonce" if action == "time" else "invalid_payload"
    assert (response.status_code, response.data["code"]) == (400, expected)
    if action == "media-signal":
        assert response.data["errors"] == [f"$.after: {code}"]


@pytest.mark.parametrize("bad,code", BAD_TEXT)
@pytest.mark.parametrize("action", KIOSK_PATHS)
def test_kiosk_session_path_checks_text_before_cache_or_domain_queries(call_device_route, action, bad, code):
    method, body = KIOSK_PATHS[action]
    response = call_device_route(adapter_route(action), method=method, body=body, sid="abcd" + bad)
    assert (response.status_code, response.data["code"], response.data["errors"]) == (
        400, "invalid_payload", [f"$.sid: {code}"])


@pytest.mark.parametrize("bad,code", BAD_TEXT)
def test_json_member_names_are_checked_and_never_echoed(call_device_route, bad, code):
    response = call_device_route(adapter_route("events"), body={"events": [{"data": {f"bad{bad}": "value"}}]})
    assert (response.status_code, response.data["code"], response.data["errors"]) == (
        400, "invalid_payload", ["$.operation_id: required", "$.type: required",
                                 "$.observed_at: required", f"$.data.<field name>: {code}"])
    response = call_device_route("devices:device-heartbeat", body={"status_snapshot": {f"bad{bad}": "value"}})
    assert (response.status_code, set(response.data), response.data["status_snapshot"]["non_field_errors"][0].code) == (
        400, {"status_snapshot"}, code)


@pytest.mark.parametrize("route,path,limit,drf", [
    ("devices:device-integration-job-report", ("external_job_id",), 120, True),
    ("devices:device-heartbeat", ("status_snapshot", "spools", 0, "colour"), 16, True),
    (adapter_route("offline-decisions"), ("decisions", 0, "digest"), 64, False),
    (adapter_route("job-report"), ("profile_consumptions", 0, "attributes", "colour"), 100, False),
])
def test_device_string_lengths_are_checked_before_domain_queries(call_device_route, route, path, limit, drf):
    body = _body(path, "x" * (limit + 1))
    if route == adapter_route("offline-decisions"):
        item = _offline_decision(**body["decisions"][0])
        response = call_device_route(route, body={"decisions": [item]})
        expected = _adapter_diagnostics("offline decision", schema_errors(OFFLINE_DECISION, item))
        assert (response.status_code, json.loads(response.render().content)) == (400, expected)
        assert f"${_path_name(path[2:])}: wrong length" in expected["errors"]
        return
    response = call_device_route(route, body=body)
    if drf:
        detail = response.data
        for part in path:
            detail = detail[part]
        assert (response.status_code, detail[0].code) == (400, "max_length")
    else:
        assert (response.status_code, response.data["code"], response.data["errors"]) == (
            400, "invalid_payload", schema_errors(_adapter_schema(route), body)[:10])
        assert f"${_path_name(path)}: wrong length" in response.data["errors"]


def test_shared_consumable_validation_rejects_unstorable_attributes_before_reading_definitions():
    from rest_framework.exceptions import ValidationError

    from apps.machines.consumable_usage import parse_entries

    entries = [{"key": "filament", "quantity": 2, "attributes": {"colour": "clear\ud800"}}]
    with pytest.raises(ValidationError) as error:
        parse_entries(None, None, entries)
    assert (error.value.status_code, error.value.get_codes()) == (400, {"consumables": "surrogate_characters_not_allowed"})
