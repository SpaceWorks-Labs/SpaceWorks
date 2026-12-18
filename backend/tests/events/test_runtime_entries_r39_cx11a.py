"""Walk real URL/service/task registries and execute unadmitted private probes.

Each probe replaces only the entry's immediate implementation, inside the real
installed scope wrapper. This exercises the runtime fence without manufacturing
hundreds of unrelated route payloads or allowing authorization/DML to run.
Retained pass-14--38 tests exercise the actual business branches under this fence.
"""
import asyncio
import json
from inspect import Parameter, isawaitable, isgenerator, isgeneratorfunction, signature
from pathlib import Path

import pytest
from celery import current_app
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.test import APIRequestFactory

from apps.encryption.crypto import decrypt_with_key_loader
from apps.encryption.events_admission import EventsAdmissionRequired, strict_active
from apps.encryption.preparation import prepare_tenants
from apps.events.credentials.preparation import prepare_event_credentials
from apps.events.models_orders import EventOrderSeat
from apps.events.runtime_registry import ENTRIES
from apps.events.services_capabilities import COMMAND_CAPABILITIES

pytestmark = pytest.mark.area_events


@pytest.fixture(scope="module")
def event_routes():
    result = []
    def walk(patterns, prefix=""):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                walk(pattern.url_patterns, prefix + str(pattern.pattern))
            elif isinstance(pattern, URLPattern) and pattern.callback.__module__.startswith("apps.events."):
                result.append((prefix + str(pattern.pattern), pattern.callback))
    walk(get_resolver().url_patterns)
    assert result
    return tuple(result)


def implementation(entry):
    """Find the actual callee enclosed by an installed strict/boundary wrapper."""
    current = entry
    while current is not None:
        code = getattr(current, "__code__", None)
        if code and Path(code.co_filename).name in {"events_admission.py", "runtime_admission.py"}:
            cells = dict(zip(code.co_freevars, current.__closure__ or (), strict=True))
            if "function" in cells:
                callee = cells["function"].cell_contents
                return getattr(callee, "__func__", callee)
        current = getattr(current, "_events_scope_entry", None) or getattr(current, "__wrapped__", None)
    pytest.fail("Entry has no installed runtime scope: " + repr(entry))


def invoke(entry, request=None):
    args, kwargs = [], {}
    for name, parameter in signature(entry).parameters.items():
        if parameter.default is not Parameter.empty:
            continue
        if parameter.kind in (Parameter.POSITIONAL_ONLY, Parameter.POSITIONAL_OR_KEYWORD):
            args.append(request if name == "request" else None)
        elif parameter.kind is Parameter.KEYWORD_ONLY:
            kwargs[name] = None
    result = entry(*args, **kwargs)
    if isawaitable(result):
        return asyncio.run(result)
    elif hasattr(result, "__enter__"):
        with result:
            pytest.fail("Unadmitted context entered")
    elif isgenerator(result):
        next(result)
    return result


def run_probe(entry, probe, monkeypatch, request=None, endpoint=None):
    assert getattr(entry, "_events_strict_entry", False), repr(entry)
    callee = implementation(entry)
    if probe is PROBES[2] and callee is implementation(prepare_event_credentials):
        # Fix pass 40: the credential engine is itself a registered entry now; probing
        # it with itself would recurse. Its unadmitted private work is tenant preparation.
        probe = PROBES[1]
    reached = []
    def private_read():
        reached.append(strict_active())
        return probe()
    def injected(*args, **kwargs):
        return __r39_private_probe()
    def injected_generator(*args, **kwargs):
        yield __r39_private_probe()
    with monkeypatch.context() as scoped:
        scoped.setitem(callee.__globals__, "__r39_private_probe", private_read)
        code = injected_generator.__code__ if isgeneratorfunction(callee) else injected.__code__
        scoped.setattr(callee, "__code__", code.replace(co_freevars=callee.__code__.co_freevars))
        if request is None:
            with pytest.raises(EventsAdmissionRequired) as caught:
                invoke(entry, request)
            assert (caught.value.status_code, caught.value.code) == (500, "events_admission_required")
        else:
            # R26 finding 6 (pass 40): an events route answers the typed internal error.
            response = invoke(endpoint or entry, request)
            assert response.status_code == 500
            assert json.loads(response.content) == {
                "detail": "Events private access requires matching live admission.",
                "code": "events_admission_required"}
    assert reached == [True]
    assert strict_active() is False


PROBES = (
    lambda: decrypt_with_key_loader("", makerspace_id=7, table="probe", pk=1,
        field="email", load_dek=lambda version: pytest.fail("unadmitted loader")),
    lambda: prepare_tenants((7,)).__enter__(),
    lambda: prepare_event_credentials((11,)).__enter__(),
    lambda: getattr(EventOrderSeat(pk=1, makerspace_id=7, event_id=11,
                                   attendee_email="private"), "attendee_email"),
)


@pytest.mark.parametrize("probe", PROBES, ids=["decrypt", "tenant", "credential", "dynamic-descriptor"])
@pytest.mark.parametrize("native", [False, True], ids=["browser", "native"])
def test_every_resolved_events_route_fails_closed(event_routes, probe, native, monkeypatch):
    # Both transports enter the scoped dispatch through the real URL callback.
    # URL callbacks remain standard DRF callbacks for the claim-route guard.
    headers = {"HTTP_AUTHORIZATION": "Bearer runtime-probe", "HTTP_X_MAKERSPACE_ID": "7"} if native else {}
    request = APIRequestFactory().get("/", **headers)
    for route, callback in event_routes:
        try:
            view = getattr(callback, "cls", None) or getattr(callback, "view_class", None)
            entry = view.dispatch if view is not None else callback
            run_probe(entry, probe, monkeypatch, request, endpoint=callback)
        except Exception as exc:
            raise AssertionError("Runtime route fence failed: " + route) from exc


@pytest.mark.parametrize("probe", PROBES, ids=["decrypt", "tenant", "credential", "dynamic-descriptor"])
def test_every_registered_service_and_task_fails_closed(probe, monkeypatch):
    declared = {key.split(":", 1)[0] for key in ENTRIES if not key.startswith(("task:", "apps.events."))}
    assert declared == set(COMMAND_CAPABILITIES)
    task_names = {"task:" + name for name, task in current_app.tasks.items()
                  if task.run.__module__.startswith("apps.events.")}
    assert task_names <= ENTRIES.keys()
    assert task_names
    for name, callback in tuple(ENTRIES.items()):
        try:
            run_probe(callback, probe, monkeypatch)
        except Exception as exc:
            raise AssertionError("Runtime service/task fence failed: " + name) from exc
