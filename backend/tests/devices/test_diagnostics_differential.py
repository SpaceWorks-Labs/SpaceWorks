"""Differential tests for the wire-validation stages of all signed device routes.

Run with Django's test settings or directly with `python -m tests.devices.test_diagnostics_differential`
from backend. The world below admits the device, switches and addressed targets and supplies
empty receipt stores. A database connection is forbidden by SimpleTestCase.
"""
from contextlib import nullcontext
from copy import deepcopy
from datetime import datetime, timezone
from functools import partial
import json
import os
from random import Random
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch
from uuid import UUID

if __name__ == "__main__":
    import django
    from django.conf import settings

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    settings.DATABASES = {}
    django.setup()

from django.test import SimpleTestCase
from rest_framework.exceptions import APIException, ErrorDetail, ValidationError
from rest_framework.renderers import JSONRenderer

from apps.devices import (
    services_adapter_access as access, services_adapter_artifacts as artifacts, services_adapter_commands as commands,
    services_adapter_config as config, services_adapter_hello as hello, services_adapter_jobs as jobs,
    services_adapter_kiosk as kiosk, services_adapter_media as media, services_adapter_offline as offline,
    services_adapter_recording as recording, services_adapter_sessions as sessions, services_adapter_status as status,
)
from apps.devices.adapters.caps import events as event_cap
from apps.devices.adapters.registry import CAPABILITIES
from apps.devices.models import AdapterAccessLog, AdapterArtifact, AdapterCommand, AdapterConfigVersion, AdapterUsageLog, Device
from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from apps.devices.serializers_commands import AckSerializer
from apps.devices.serializers_integrations import HeartbeatSerializer, JobReportSerializer
from apps.devices.serializers_labels import LabelResultSerializer
from apps.devices.serializers_printers import ResultSerializer, StrictSerializer, TelemetrySerializer
from apps.devices.services_adapter_core import check, check_storage_envelope
from apps.devices.views_adapter import AdapterBindingsView, AdapterCommandLeaseView
from apps.devices.views_adapter_base import SignedAdapterView
from apps.devices.views_adapter_media import AdapterAccessCacheView, AdapterArtifactCompleteView, AdapterConfigView
from apps.devices.views_adapter_more import AdapterJobFileView, AdapterJobLeaseView, AdapterKioskSessionView, AdapterMediaSignalView
from apps.devices.views_integrations import DeviceIntegrationQueueView
from apps.devices.views_labels import LabelContentView
from apps.machines.models import MachineSession
from apps.makerspaces.models import Makerspace
from tests.devices._head_validators import adapter as head
from tests.devices._head_validators import serializers as head_drf

DEVICE_ID = UUID(int=1)
BINDING_ID = str(UUID(int=2))
OPERATION = str(UUID(int=3))
NOW = datetime(2099, 1, 1, tzinfo=timezone.utc)
EPOCH_START = datetime(1970, 1, 1, tzinfo=timezone.utc)
BINDING = SimpleNamespace(pk=UUID(BINDING_ID), machine_id=1, target_type="machine",
                          created_at=EPOCH_START, capabilities=tuple(CAPABILITIES))

DRF = {
    "heartbeat": (head_drf.HeartbeatSerializer, HeartbeatSerializer, {"status_snapshot": {
        "schema_version": 1, "observed_at": 1, "state": "idle", "clear_token": "print_1",
        "temperatures": {"nozzle": 200, "bed": 60},
        "spools": [{"slot": 0, "material": "PLA", "colour": "clear"}, {"slot": 1, "material": "PETG"}],
    }}),
    "command-lease": (head_drf.StrictSerializer, StrictSerializer, {}),
    "command-ack": (head_drf.AckSerializer, AckSerializer, {"lease_token": "x" * 32}),
    "printer-job-telemetry": (head_drf.TelemetrySerializer, TelemetrySerializer, {
        "external_job_id": "run_1", "telemetry_state": "idle", "progress_percent": 6,
    }),
    "printer-job-result": (head_drf.ResultSerializer, ResultSerializer, {
        "operation_id": OPERATION, "external_job_id": "run_1", "outcome": "completed", "actual_minutes": 1,
        "consumptions": [{"machine_consumable_id": 1, "quantity": "0.25"}],
    }),
    "label-command-result": (head_drf.LabelResultSerializer, LabelResultSerializer, {
        "operation_id": OPERATION, "outcome": "succeeded", "result_code": "ok",
    }),
    "integration-job-report": (head_drf.JobReportSerializer, JobReportSerializer, {
        "event": "completed", "operation_id": OPERATION, "external_job_id": "run_1", "actual_minutes": 1,
        "consumptions": [{"machine_consumable_id": 1, "quantity": "0.25"}],
    }),
}

# Call the service itself so changed labels, preflights and selector diagnostics appear in the diff.
SCHEMA_ROUTES = {
    "hello": (hello, hello.hello, hello.HELLO, ()),
    "command-ack": (commands, commands.acknowledge, commands.ACK, (DEVICE_ID,)),
    "access": (access, access.authorize, access.REQUEST, ()),
    "session-start": (sessions, sessions.start, sessions.START, ()),
    "session-stop": (sessions, sessions.stop, sessions.STOP, (DEVICE_ID,)),
    "usage": (sessions, sessions.log_usage, sessions.LOG, ()),
    "job-ack": (jobs, jobs.acknowledge, jobs.ACK, (DEVICE_ID,)),
    "job-progress": (jobs, jobs.progress, jobs.PROGRESS, (DEVICE_ID,)),
    "job-report": (jobs, jobs.report, jobs.REPORT, (DEVICE_ID,)),
    "kiosk-start": (kiosk, kiosk.start, kiosk.SESSION_START, ()),
    "kiosk-scan": (kiosk, kiosk.scan, kiosk.SCAN, ("a" * 32,)),
    "kiosk-evidence": (kiosk, kiosk.evidence, kiosk.EVIDENCE, ("a" * 32,)),
    "kiosk-issue": (kiosk, kiosk.issue, kiosk.ISSUE, ("a" * 32,)),
    "kiosk-return": (kiosk, kiosk.return_, kiosk.RETURN, ("a" * 32,)),
    "media-signal": (media, media.adapter_signal, media.SIGNAL, (DEVICE_ID,)),
    "media-snapshot": (media, media.store_frame, media.FRAME, (DEVICE_ID,)),
    "media-recording": (recording, recording.recording_upload, recording.RECORDING, (DEVICE_ID,)),
    "artifact-request": (artifacts, artifacts.request_upload, artifacts.REQUEST, ()),
    "config-ack": (config, config.acknowledge, config.ACK, ()),
}
BODYLESS = {
    ("label-command-content", "GET"): (LabelContentView, (DEVICE_ID,)),
    ("integration-queue", "GET"): (DeviceIntegrationQueueView, ()),
    ("adapter-bindings", "GET"): (AdapterBindingsView, ()),
    ("adapter-command-lease", "POST"): (AdapterCommandLeaseView, ()),
    ("adapter-job-lease", "POST"): (AdapterJobLeaseView, ()),
    ("adapter-job-file", "GET"): (AdapterJobFileView, (DEVICE_ID,)),
    ("adapter-kiosk-end", "DELETE"): (AdapterKioskSessionView, ("a" * 32,)),
    ("adapter-artifact-complete", "POST"): (AdapterArtifactCompleteView, (DEVICE_ID,)),
    ("adapter-config", "GET"): (AdapterConfigView, ()),
}
QUERIES = {
    "access-cache": ("binding_id", BINDING_ID, head.access_cache),
    "time": ("nonce", "abcdefghijklmnop", head.time_nonce),
    "media-signal": ("after", "123", head.media_after),
}


def example(schema):
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = kind[0]
    if "enum" in schema:
        return schema["enum"][0]
    if kind == "object":
        return {key: example(field) for key, field in schema.get("properties", {}).items()}
    if kind == "array":
        return [example(schema["items"])]
    if kind == "string":
        if schema.get("format") == "uuid":
            return BINDING_ID
        return "x" * max(1, schema.get("minLength", 1))
    if kind == "boolean":
        return False
    if kind in ("integer", "number"):
        return max(1, schema.get("minimum", 0))
    return None


def leaves(value, path=()):
    yield path
    if isinstance(value, dict):
        for key, child in value.items():
            yield from leaves(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from leaves(child, (*path, index))


def payloads(seed, sample):
    """Generate distinct mutations, including new unknown-field cases on repeats."""
    seen = set()
    for index, value in enumerate(mutations(seed, sample)):
        signature = json.dumps(value, sort_keys=True)
        if signature in seen:
            fields = value if isinstance(value, dict) else {"value": value}
            value = {**fields, f"unexpected_case_{index}": [index, {"nested": True}]}
            signature = json.dumps(value, sort_keys=True)
        seen.add(signature)
        yield value


def mutations(seed, sample):
    """Mutate valid seeds at every depth, and vary batch membership and error order."""
    random = Random(seed)
    yield deepcopy(sample)
    yield {"missing": True}
    yield []
    yield None
    paths = list(leaves(sample))
    for index in range(320):
        body = deepcopy(sample)
        path = random.choice(paths)
        owner = body
        for key in path[:-1]:
            owner = owner[key]
        wrong = random.choice([None, False, index + 101, "!" * (1500 + index),
                               {"extra": [[index], {"deeper": index + 1}]}, [index, {}]])
        if not path:
            yield random.choice([wrong, {}, {"extra": wrong}, {f"unknown_{index}": wrong}])
            continue
        field = path[-1]
        selected = owner[field]
        mutation = index % 6
        if mutation == 0:
            del owner[field]
        elif mutation == 1 and isinstance(selected, dict):
            selected[f"unknown_{index}"] = wrong
        elif mutation == 2 and isinstance(selected, list) and selected:
            selected.insert(random.randrange(len(selected) + 1), wrong)
        else:
            owner[field] = wrong
        yield body


def batch_sample(name):
    if name == "events":
        return {"events": [
            {"type": "adapter.note", "observed_at": 1, "operation_id": OPERATION, "data": {"message": "log"}},
            {"type": "adapter.error", "observed_at": 2, "operation_id": str(UUID(int=4)),
             "data": {"code": "jam", "detail": "feed jammed"}},
        ]}
    if name == "status":
        return {"items": [{"binding_id": BINDING_ID, "observed_at": as_of, "state": "idle", "error_detail": "warm",
                           "error_codes": ["unknown"], "interlocks": {"filter_ok": False}}
                          for as_of in (1, 2)]}
    return {"decisions": [
        {"operation_id": str(UUID(int=key)), "binding_id": BINDING_ID,
         "reason": "ok", "allowed": True, "digest": "a" * 64, "decided_at": 1}
        for key in (3, 4)
    ]}


def typed_detail(value):
    if isinstance(value, dict):
        return [(key, typed_detail(child)) for key, child in value.items()]
    if isinstance(value, list):
        return [typed_detail(child) for child in value]
    return str(value), value.code


def diagnostics(validate, payload):
    try:
        validate(payload)
    except APIException as error:
        return error.status_code, json.loads(JSONRenderer().render(error.detail)), typed_detail(error.detail)
    return None


def adapter_diagnostics(label, errors):
    body = {"detail": f"The {label} does not match the contract.", "code": "invalid_payload", "errors": errors}
    encoded = {key: [ErrorDetail(item, "invalid_payload") for item in value] if isinstance(value, list)
               else ErrorDetail(value, "invalid_payload") for key, value in body.items()}
    return 400, body, typed_detail(encoded)


def serializer_validation(serializer, body):
    serializer(data=body).run_validation(body)


def baseline_validation(serializer, body):
    """The old serializers, except that a body that is no object now has DRF's usual shape (c04766918)."""
    try:
        serializer_validation(serializer, body)
    except ValidationError as error:
        if body is not None and isinstance(error.detail, list):  # a null body keeps its bare list
            raise ValidationError({"non_field_errors": error.detail}) from error
        raise


class ValidationComplete(Exception):
    """Stop a live service immediately after it accepts the wire contract."""


def empty_rows(first=None):
    rows = MagicMock()
    rows.first.return_value = first
    rows.filter.return_value = rows
    rows.select_for_update.return_value = rows
    rows.values_list.return_value = rows
    rows.exists.return_value = False
    rows.__getitem__.return_value = []
    return rows


class DiagnosticsDifferential(SimpleTestCase):
    maxDiff = None

    def setUp(self):
        self.device = Device(id=DEVICE_ID, makerspace=Makerspace(pk=1), key_version=1, kind=Device.Kind.ADAPTER)
        job = SimpleNamespace(external_job_id="run")
        command = SimpleNamespace(kind=jobs.KIND, status="leased", binding_id=BINDING.pk,
                                  created_at=NOW, capability="status")
        session = SimpleNamespace(ended_at=None)
        def prepare_report(*_args, prepare, **_kwargs):
            return prepare(False)

        for module in (access, artifacts, commands, config, hello, kiosk, sessions, status):
            self.enterContext(patch.object(module, "adapter_device", return_value=self.device))
            if hasattr(module, "require_adapters"):
                self.enterContext(patch.object(module, "require_adapters"))
        for model in (AdapterArtifact, AdapterConfigVersion, AdapterCommand):
            self.enterContext(patch.object(model.objects, "select_for_update",
                                           return_value=empty_rows(command if model is AdapterCommand else None)))
        for model in (AdapterAccessLog, AdapterUsageLog, MachineSession):
            self.enterContext(patch.object(model.objects, "filter",
                                           return_value=empty_rows(session if model is MachineSession else None)))
        for target, kwargs in (
            ("django.db.transaction.atomic", {"side_effect": nullcontext}),
            ("apps.devices.adapter_access.locked_report_binding", {"return_value": BINDING}),
            ("apps.devices.services_adapter_status.locked_report_binding", {"return_value": BINDING}),
            ("apps.devices.services_adapter_status.record_activity_locked", {}),
            ("apps.devices.services_adapter_status._config_version", {"return_value": 0}),
            ("apps.devices.services_adapter_status._store_one", {"return_value": "stored"}),
            ("apps.devices.services_adapter_status._event_receipt", {"return_value": None}),
            ("apps.devices.services_adapter_config.sign", {"return_value": (1, "signature")}),
            ("apps.devices.services_adapter_config.kid_now", {"return_value": 1}),
            ("apps.devices.services_adapter_config.signed_read_admission",
             {"side_effect": lambda *_args, **_kwargs: nullcontext(self.device)}),
            ("apps.devices.views_adapter_media.offline.build", {"return_value": {}}),
            ("apps.devices.views_adapter_more.media.adapter_poll", {"return_value": {}}),
            ("apps.devices.views_printer_common.SignedDeviceView.initial", {}),
            ("apps.devices.views_integrations.require_integrations", {}),
            ("apps.devices.views_integrations.job_queue", {"return_value": {}}),
            ("apps.devices.views_integrations.QueueSerializer", {}),
            ("apps.devices.views_labels.command_content", {"return_value": (b"zip", "labels.zip")}),
        ):
            self.enterContext(patch(target, **kwargs))
        self.enterContext(patch.object(status.timezone, "now", return_value=NOW))
        for module, name, options in (
            (commands, "locked_report_binding", {"return_value": BINDING}),
            (artifacts, "_kind_gate", {}),
            (sessions, "locked_report_binding", {"return_value": BINDING}),
            (sessions, "_owns_session", {"return_value": True}),
            (sessions, "_report_receipts", {"return_value": empty_rows()}),
            (jobs, "require_adapters", {}),
            (jobs, "lock_printer_tenant", {}),
            (jobs, "_own_job", {"return_value": (self.device, job, command)}),
            (jobs, "adapter_device", {"return_value": self.device}),
            (jobs, "owned_job", {"return_value": (job, command)}),
            (jobs, "live_target", {}),
            (jobs, "require_result_command", {}),
            (jobs, "target_audits", {}),
            (jobs, "claim_result", {"side_effect": prepare_report}),
            (kiosk, "_space", {"return_value": self.device.makerspace}),
            (kiosk, "_session", {"side_effect": lambda *_, **_kwargs: nullcontext((self.device, None, self.device.makerspace))}),
            (kiosk, "_handover_receipt", {"return_value": None}),
            (media, "_adapter_watch", {}),
            (media, "_live", {}),
            (hello, "active_bindings", {"return_value": []}),
            (commands, "lease", {"return_value": {}}),
            (jobs, "lease", {"return_value": {}}),
            (jobs, "files", {"return_value": {}}),
            (kiosk, "end", {"return_value": {}}),
            (artifacts, "complete", {"return_value": {}}),
            (config, "fetch", {"return_value": {}}),
        ):
            self.enterContext(patch.object(module, name, **options))
        self.enterContext(patch("apps.machines.sessions_state.require_sessions"))
        MachineSession.objects.filter.return_value.values_list.return_value = empty_rows(1)

    def live_schema(self, action, body):
        module, service, contract, addresses = SCHEMA_ROUTES[action]

        def finish_after_validation(schema, value, **kwargs):
            check(schema, value, **kwargs)
            if schema is contract and value is body:
                raise ValidationComplete

        with patch.object(module, "check", side_effect=finish_after_validation):
            try:
                service(self.device, *addresses, body)
            except ValidationComplete:
                return
        self.fail(f"{action} returned without reaching its input validator")

    def events(self, body):
        current = status
        event_cap.check_event_input(current.EVENTS_BODY, current.EVENT_ITEM, body, current._event_types(body))
        check(current.EVENTS_BODY, body, label="events body")
        current._prepare_events(self.device, None, CAPABILITIES, body["events"], NOW)

    def offline(self, body):
        # The order of offline.reconcile, which stops at the outer body before it reads one decision.
        check_storage_envelope(offline.OFFLINE_BODY, body, label="offline decisions")
        offline._check_offline_storage(body)
        check(offline.OFFLINE_BODY, body, label="offline decisions")
        offline._prepare_batch(self.device, body, NOW, EPOCH_START)

    def view(self, factory, method, args, body=None, **query):
        view = factory()
        request = SimpleNamespace(user=self.device, method=method, body=b"json" if body is not None else b"",
                                  data=body, query_params=query)
        if isinstance(view, SignedAdapterView):
            view.initial(request)
        return getattr(view, method.lower())(request, *args)

    def query(self, action, field, value, body=None):
        query = {field: value} if value is not None else {}
        if action == "time":
            from apps.devices.views_adapter_media import AdapterTimeView
            return self.view(AdapterTimeView, "GET", (), body, **query)
        if action == "access-cache":
            return self.view(AdapterAccessCacheView, "GET", (), body, **query)
        return self.view(AdapterMediaSignalView, "GET", (DEVICE_ID,), body, **query)

    def route_cases(self):
        for action, (baseline, current, sample) in DRF.items():
            yield (action, "POST"), partial(baseline_validation, baseline), partial(serializer_validation, current), sample
        for action in SCHEMA_ROUTES:
            baseline = partial(head.check, head.SCHEMAS[action], label=head.LABELS[action])
            yield (f"adapter-{action}", "POST"), baseline, partial(self.live_schema, action), example(head.SCHEMAS[action])
        yield ("adapter-status", "POST"), lambda body: head.status_report(body, BINDING.capabilities), partial(
            status.store_status, self.device), batch_sample("status")
        yield ("adapter-events", "POST"), head.events, self.events, batch_sample("events")
        yield ("adapter-offline-decisions", "POST"), head.offline_decisions, self.offline, batch_sample("offline-decisions")
        for (action, verb), (view, args) in BODYLESS.items():
            yield (action, verb), lambda _body: None, partial(self.view, view, verb, args), {}
        for action, (field, value, baseline) in QUERIES.items():
            def original(payload, baseline=baseline, field=field, action=action):
                query = payload.get("query") if isinstance(payload, dict) else None
                baseline(query.get(field, "0" if action == "media-signal" else "") if isinstance(query, dict) else "")
            def current(payload, action=action, field=field):
                query = payload.get("query") if isinstance(payload, dict) else None
                self.query(action, field, query.get(field) if isinstance(query, dict) else None, payload)
            yield (f"adapter-{action}", "GET"), original, current, {"query": {field: value}}

    def test_generated_clean_payloads_match_head(self):
        routes = list(self.route_cases())
        registered = {(name.removeprefix("devices:device-"), method)
                      for (name, method), route in DEVICE_ROUTES.items() if route.auth_mode == DEVICE_SIGNATURE}
        self.assertEqual(len(routes), 41)
        self.assertEqual({route for route, *_ in routes}, registered)
        for seed, (route, baseline, current, sample) in enumerate(routes, start=1914):
            for index, payload in enumerate(payloads(seed, sample)):
                if route[1] == "GET" and isinstance(payload, dict) and isinstance(payload.get("query"), dict):
                    # QueryDict returns wire strings. The body generator also exercises the ignored GET body.
                    payload["query"] = {key: str(value) for key, value in payload["query"].items()}
                with self.subTest(route=route, seed=seed, index=index, payload=repr(payload)[:500]):
                    self.assertEqual(diagnostics(current, payload), diagnostics(baseline, payload))

    def test_class_s_appends_to_head_diagnostics(self):
        for route, baseline, current, sample in self.route_cases():
            for bad, code in (("\x00", "null_characters_not_allowed"), ("\ud800", "surrogate_characters_not_allowed")):
                with self.subTest(route=route, code=code):
                    action, verb = route
                    candidate = {**sample, "probe": [{"leaf": bad}]}
                    original = diagnostics(baseline, candidate)
                    if action in DRF and verb == "POST":
                        # Force a DRF error at the same field; strict serializers report unknown keys.
                        candidate = {**sample, "probe": bad}
                        exc = diagnostics(baseline, candidate)
                        self.assertIsNotNone(exc)
                        status, content, detail = exc
                        message = ("Null characters are not allowed." if bad == "\x00"
                                   else "Surrogate characters are not allowed: U+D800.")
                        content["probe"] = [content["probe"], message]
                        detail = [(key, [value, (message, code)] if key == "probe" else value)
                                  for key, value in detail]
                        self.assertEqual(diagnostics(current, candidate), (status, content, detail))
                    else:
                        actual = diagnostics(current, candidate)
                        if original is None or verb == "GET":
                            expected = adapter_diagnostics("body", [f"$.probe[0].leaf: {code}"])
                        else:
                            content = original[1]
                            label = content["detail"].removeprefix("The ").removesuffix(" does not match the contract.")
                            expected = adapter_diagnostics(label, [*content["errors"], f"$.probe[0].leaf: {code}"])
                        self.assertEqual(actual, expected)

    def test_query_storage_errors_preserve_head_code_and_detail(self):
        for action, (field, sample, baseline) in QUERIES.items():
            for bad, code in (("\x00", "null_characters_not_allowed"), ("\ud800", "surrogate_characters_not_allowed")):
                with self.subTest(action=action, code=code):
                    current = partial(self.query, action, field)
                    native = diagnostics(baseline, sample[:4])
                    if action == "media-signal":
                        expected = adapter_diagnostics("query", [f"$.after: {code}"])
                    else:
                        status_code, response, details = native
                        message = f"$.{field}: {code}"
                        response["errors"] = [message]
                        details.append(("errors", [(message, response["code"])]))
                        expected = status_code, response, details
                    self.assertEqual(diagnostics(current, sample[:4] + bad), expected)
        time = partial(self.query, "time", "nonce")
        # The old pattern let a line break through at the end; the nonce is signed, so it is refused now (c04766918).
        self.assertIsNone(diagnostics(head.time_nonce, "abcdefghijklmnop\n"))
        self.assertEqual(diagnostics(time, "abcdefghijklmnop\n"), diagnostics(head.time_nonce, "short"))
        poll = partial(self.query, "media-signal", "after")
        for cursor in ("z" * 200, "9" * 20, "5"):
            self.assertEqual(diagnostics(poll, cursor), diagnostics(head.media_after, cursor))

    def test_storage_error_is_appended_after_head_error_limit(self):
        action = "hello"
        body = {f"unknown_{index}": index for index in range(12)}
        body["probe"] = "text\x00"
        original = diagnostics(partial(head.check, head.SCHEMAS[action], label=head.LABELS[action]), body)
        expected = adapter_diagnostics("hello", [*original[1]["errors"], "$.probe: null_characters_not_allowed"])
        self.assertEqual(diagnostics(partial(self.live_schema, action), body), expected)

    def test_batches_keep_first_failure_and_relative_paths(self):
        decisions = batch_sample("offline-decisions")["decisions"]
        events = batch_sample("events")["events"]
        snapshots = batch_sample("status")["items"]
        for baseline, current, body in (
            (head.offline_decisions, self.offline, {"decisions": [{**decisions[0], "reason": "r" * 49}, 5]}),
            (head.offline_decisions, self.offline, {"decisions": [{**decisions[0], "reason": "r" * 49,
                                                                  "operation_id": "bad"}]}),
            (partial(head.status_report, capabilities=BINDING.capabilities),
             partial(status.store_status, self.device),
             {"items": [{**snapshots[0], "error_detail": "x" * 201}]}),
            (head.events, self.events, {"events": [{key: val for key, val in
                                                   {**events[0], "data": {"message": "x" * 201}}.items()
                                                   if key != "observed_at"}]}),
            (head.events, self.events, {"events": [{**events[0], "data": {}},
                                                  {**events[1], "data": {"detail": "x" * 201}}]}),
        ):
            with self.subTest(body=body):
                self.assertIsNotNone(diagnostics(baseline, body))
                self.assertEqual(diagnostics(current, body), diagnostics(baseline, body))
        for body, expected in (
            ({"events": [{**events[0], "data": {"message": "bad\x00"}}]},
             adapter_diagnostics("event data", ["$.message: null_characters_not_allowed"])),
            ({"events": [{**events[0], "observed_at": [], "data": {"message": "bad\x00"}}]},
             adapter_diagnostics("event", ["$.observed_at: expected integer",
                                           "$.data.message: null_characters_not_allowed"])),
            ({"events": [{**events[0], "data": {}}, {**events[1], "data": {"detail": "bad\x00"}}]},
             adapter_diagnostics("event data", ["$.message: required"])),
        ):
            self.assertEqual(diagnostics(self.events, body), expected)


if __name__ == "__main__":
    unittest.main()
