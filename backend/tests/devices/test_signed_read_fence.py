"""Signed GETs lock current read authority without the PII write fence."""
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
from uuid import uuid4

import pytest
from django.db import OperationalError, connection, connections, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.core.lock_order import lock_makerspace_rows
from apps.devices import (
    authentication, services_adapter_config, services_adapter_hello, services_adapter_jobs,
    services_adapter_media, services_adapter_offline, services_integration_queue, services_label_delivery,
)
from apps.devices.models import AdapterAccessCache, AdapterBinding, Device, DeviceRequestNonce, PrinterDeviceBinding
from apps.devices.route_registry import DEVICE_ROUTES, DEVICE_SIGNATURE
from apps.devices.services_commands import acknowledge, lease_command
from apps.devices.services_printer_bindings import update_binding
from apps.encryption.write_fence import TENANT_LOCK_NAMESPACE, close_makerspace, reopen
from apps.makerspaces.models import Makerspace
from tests.devices.helpers import enroll, signed_headers
from tests.devices.helpers_labels import adapter_label_case, label_case, signed_call
from tests.devices.sim_agent import accepted_request, integrated_case
from tests.module_helpers import disable_module
from tests.parity_0120.adapter_api.adapter_case import adapter_case
from tests.parity_0120.adapter_api.test_job_dispatch import dispatched, lease_and_ack
from tests.parity_0120.adapter_api.test_media_label_notify import watching
from tests.parity_0120.adapter_media.test_history_diagnostics_cache_config import CACHE

pytestmark = pytest.mark.django_db(transaction=True)

READ_ROUTES = (
    "integration-queue", "label-command-content", "adapter-bindings", "adapter-job-file",
    "adapter-media-signal", "adapter-access-cache", "adapter-config", "adapter-time",
)


def test_closed_fence_cases_cover_the_signed_get_registry():
    assert {f"devices:device-{route}" for route in READ_ROUTES} == {
        name for (name, method), entry in DEVICE_ROUTES.items()
        if method == "GET" and entry.auth_mode == DEVICE_SIGNATURE
    }


def prepare_read(route, *, label_adapter=False):
    slug = f"fence-{route}"
    args, query = [], {}
    if route == "integration-queue":
        case = integrated_case(slug)
        row = accepted_request(case)
        expected = {"machine_id": case["machine"].pk, "integration_kind": "printer_agent"}
        return case, args, query, expected, row.pk
    if route == "label-command-content":
        if label_adapter:
            case = adapter_label_case(slug)
            lease = lease_command(case["principal"])
            assert lease["label_command_id"] == case["label"].pk
            acknowledge(case["principal"], case["label"].command_id, lease["lease_token"])
        else:
            case = label_case(slug, acknowledged=True)
        return case, [case["label"].pk], query, {}, None

    if route == "adapter-job-file":
        case = dispatched(slug)
        job_id = lease_and_ack(case)["job_id"]
        args, expected = [job_id], {"job_id": job_id, "files": []}
    elif route == "adapter-media-signal":
        case, watch = watching(slug)
        assert (watch.status_code, watch.data.get("code")) == (201, None)
        args, query, expected = [watch.data["id"]], {"after": 0}, {"signals": []}
    elif route == "adapter-access-cache":
        case = adapter_case(slug, caps=CACHE)
        query = {"binding_id": case["binding_id"]}
        expected = {"binding_id": case["binding_id"], "entries": []}
    else:
        case = adapter_case(slug, caps=("status", "events"))
        if route == "adapter-bindings":
            expected = {"bindings": [{"id": case["binding_id"], "target_type": "machine",
                                      "machine_id": case["machine"].pk, "target_id": "", "external_ref": "",
                                      "capabilities": ["events"]}]}
        elif route == "adapter-config":
            expected = {"version": 0, "config": {}}
        else:
            query = expected = {"nonce": uuid4().hex}
    return case, args, query, expected, None


def signed_get(case, route, args, query, *, private=None):
    target = reverse(f"devices:device-{route}", args=args)
    if query:
        target = f"{target}?{urlencode(query)}"
    device = case["device"]
    if private is None:
        private = case["sim"].private if "sim" in case else case["private"]
    headers = signed_headers(device.pk, device.key_version, private, target=target, method="GET")
    return APIClient().get(target, **headers)


def after_signature(monkeypatch, change):
    original = authentication.claim_signed_request

    def claim_then_change(**kwargs):
        principal = original(**kwargs)
        change()
        return principal

    monkeypatch.setattr(authentication, "claim_signed_request", claim_then_change)


@pytest.mark.parametrize("route", READ_ROUTES)
def test_signed_get_succeeds_with_a_closed_pii_write_fence(route):
    case, args, query, expected, queue_job_id = prepare_read(route)
    actor = case.get("actor") or case["manager"]
    space_id = case["space"].pk

    def read_on_separate_connection():
        try:
            return signed_get(case, route, args, query)
        finally:
            connections.close_all()

    operation = close_makerspace(space_id, "enable_transition", actor.pk)
    try:
        with ThreadPoolExecutor(max_workers=1) as worker, transaction.atomic(), connection.cursor() as cursor:
            # Use the same advisory lock as a tenant key operation, on a different connection from the GET.
            cursor.execute("SELECT pg_advisory_xact_lock(%s, %s)", [TENANT_LOCK_NAMESPACE, space_id])
            response = worker.submit(read_on_separate_connection).result(timeout=10)
    finally:
        reopen(operation, actor.pk)

    assert response.status_code == 200, response.content
    if route == "label-command-content":
        assert response["Content-Type"] == "application/zip"
        assert response["Content-Disposition"] == f'attachment; filename="qr-labels-{args[0]}.zip"'
        assert response.content.startswith(b"PK\x03\x04")
    else:
        data = response.json()
        assert data.get("code") is None
        assert {key: data[key] for key in expected} == expected
        if queue_job_id is not None:
            assert [(row["service_request_id"], row["status"]) for row in data["jobs"]] == [(queue_job_id, "accepted")]
        if route in ("adapter-access-cache", "adapter-time"):
            assert data["signature"]


def test_signed_ack_still_respects_the_closed_pii_write_fence():
    case = label_case("fence-signed-ack", sent=True)
    lease = lease_command(case["principal"])
    command_id = case["label"].command_id
    assert lease["command_id"] == command_id
    body = {"lease_token": lease["lease_token"]}
    nonces = DeviceRequestNonce.objects.filter(device=case["device"])
    nonce_count = nonces.count()

    operation = close_makerspace(case["space"].pk, "enable_transition", case["actor"].pk)
    try:
        response = signed_call(case, "devices:device-command-ack", pk=command_id, body=body)
        assert (response.status_code, response.data.get("code")) == (503, "pii_write_fenced"), response.content
        assert nonces.count() == nonce_count + 1
        case["label"].refresh_from_db()
        command = case["label"].command
        assert (command.status, command.acknowledged_at) == ("leased", None)
    finally:
        reopen(operation, case["actor"].pk)

    response = signed_call(case, "devices:device-command-ack", pk=command_id, body=body)
    assert (response.status_code, response.data.get("code"), response.data["status"]) == (200, None, "acknowledged")


@pytest.mark.parametrize("route", ("adapter-config", "adapter-bindings", "adapter-time", "integration-queue"))
def test_signed_get_conceals_response_when_the_key_rotates_after_signature(route, monkeypatch):
    case, args, query, expected, _ = prepare_read(route)
    device = case["device"]
    version = device.key_version
    config = {"label": "published after rotation"}

    def rotate():
        try:
            grant = case["client"].post(reverse("devices:admin-device-enrollment-create", args=[device.pk]))
            assert (grant.status_code, grant.data.get("code"), grant.data["purpose"]) == (201, None, "rotate")
            rotated, new_private, _ = enroll(grant.data)
            assert (rotated.status_code, rotated.data.get("code")) == (200, None)
            if route == "adapter-config":
                url = reverse("devices:admin-adapter-config-versions", args=[device.pk])
                pushed = case["client"].post(url, {"config": config}, format="json")
                assert (pushed.status_code, pushed.data.get("code"), pushed.data["version"]) == (201, None, 1)
            return new_private
        finally:
            connections.close_all()

    new_private = None

    with ThreadPoolExecutor(max_workers=1) as worker, monkeypatch.context() as patch:
        def rotate_before_selection():
            nonlocal new_private
            new_private = worker.submit(rotate).result(timeout=10)

        after_signature(patch, rotate_before_selection)
        refused = signed_get(case, route, args, query)

    assert new_private is not None
    assert (refused.status_code, refused.json().get("code")) == (404, "not_found"), refused.content
    assert not (expected.keys() & refused.json().keys())
    device.refresh_from_db()
    assert device.key_version == version + 1
    response = signed_get(case, route, args, query, private=new_private)
    assert (response.status_code, response.json().get("code")) == (200, None), response.content
    if route == "adapter-config":
        assert response.json() == {"version": 1, "config": config}


# After the nonce claim, the discovery reads conceal a tenant that stopped serving.
# The queue and the source-gated routes retain their respective typed refusals.
DISCOVERY = ("adapter-bindings", "adapter-config", "adapter-time")


@pytest.mark.parametrize("route", READ_ROUTES)
@pytest.mark.parametrize("state", ("suspended", "archived"))
@pytest.mark.allow_unadmitted_write(reason="The test itself closes the space inside the request.")
def test_signed_get_refuses_when_the_tenant_stops_serving_after_signature(route, state, monkeypatch):
    case, args, query, _, _ = prepare_read(route)

    def stop_serving():
        with transaction.atomic():
            space = Makerspace.objects.select_for_update().get(pk=case["space"].pk)
            if state == "suspended":
                space.lifecycle_state = Makerspace.LifecycleState.SUSPENDED
                space.save(update_fields=["lifecycle_state"])
            else:
                space.archived_at = timezone.now()
                space.save(update_fields=["archived_at"])

    after_signature(monkeypatch, stop_serving)
    response = signed_get(case, route, args, query)
    if route in DISCOVERY:
        expected = (404, "not_found")
    elif route == "integration-queue" or state == "archived":
        expected = (403, "permission_denied")
    else:
        expected = (423, "space_suspended")
    assert (response.status_code, response.json().get("code")) == expected, response.content


def binding_rows(case, route):
    if route == "integration-queue":
        return PrinterDeviceBinding.objects.filter(pk=case["binding"].pk)
    return AdapterBinding.objects.filter(pk=case.get("label_binding_id") or case["binding_id"])


@pytest.mark.parametrize("route", [route for route in READ_ROUTES if route not in ("adapter-config", "adapter-time")])
def test_signed_get_resolves_only_bindings_still_live_after_signature(route, monkeypatch):
    case, args, query, _, _ = prepare_read(route, label_adapter=True)

    def disable_binding():
        if route == "integration-queue":
            update_binding(case["actor"], case["binding"].pk, {"enabled": False})
            assert accepted_request(case).status == "accepted"
        else:
            with transaction.atomic():
                lock_makerspace_rows((case["space"].pk,), role="write", no_key=True).get()
                assert binding_rows(case, route).update(enabled=False) == 1

    after_signature(monkeypatch, disable_binding)
    response = signed_get(case, route, args, query)
    if route == "adapter-bindings":
        assert (response.status_code, response.json().get("code"), response.json()) == (200, None, {"bindings": []})
    else:
        # HEAD label_access.py:43-50 checks the caller's print capability before any target lookup.
        expected = (403, "permission_denied") if route == "label-command-content" else (404, "not_found")
        assert (response.status_code, response.json().get("code")) == expected, response.content


@pytest.mark.parametrize(("route", "owner", "select"), [
    ("integration-queue", services_integration_queue, "jobs_in_command_scope"),
    ("label-command-content", services_label_delivery, "build_batch_zip"),
    ("adapter-bindings", services_adapter_hello, "binding_payload"),
    ("adapter-job-file", services_adapter_jobs, "_own_job"),
    ("adapter-media-signal", services_adapter_media, "_since"),
    ("adapter-access-cache", services_adapter_offline, "sign"),
    ("adapter-config", services_adapter_config.AdapterConfigVersion.objects, "filter"),
    ("adapter-time", services_adapter_config, "sign"),
])
def test_signed_get_holds_admission_locks_during_selection(route, owner, select, monkeypatch):
    case, args, query, _, _ = prepare_read(route, label_adapter=True)
    tenants = Makerspace.objects.filter(pk=case["space"].pk)
    rows = [tenants, Device.objects.filter(pk=case["device"].pk)]
    if route not in ("adapter-config", "adapter-time"):
        rows.append(binding_rows(case, route))

    def check_locks():
        try:
            # KEY SHARE allows a no-key writer, but prevents a pause/archive taking FOR UPDATE.
            with transaction.atomic():
                assert tenants.select_for_update(no_key=True, nowait=True).get().pk == case["space"].pk
            for queryset in rows:
                with pytest.raises(OperationalError) as error, transaction.atomic():
                    queryset.select_for_update(nowait=True).get()
                cause = error.value.__cause__
                assert (getattr(cause, "sqlstate", None) or getattr(cause, "pgcode", None)) == "55P03"
        finally:
            connections.close_all()

    original = getattr(owner, select)
    checked = False
    with ThreadPoolExecutor(max_workers=1) as worker:
        def select_with_locks(*args, **kwargs):
            nonlocal checked
            result = original(*args, **kwargs)
            if not checked:
                worker.submit(check_locks).result(timeout=10)
                checked = True
            return result

        monkeypatch.setattr(owner, select, select_with_locks)
        response = signed_get(case, route, args, query)
    assert checked
    data = response.json() if route != "label-command-content" or response.status_code != 200 else {}
    assert (response.status_code, data.get("code")) == (200, None), response.content


def test_cache_refuses_and_rolls_back_if_its_module_switch_closes_during_selection(monkeypatch):
    route = "adapter-access-cache"
    case, args, query, _, _ = prepare_read(route)
    original = services_adapter_offline.sign

    def switch_off():
        try:
            with transaction.atomic():
                space = Makerspace.objects.select_for_update(no_key=True, nowait=True).get(pk=case["space"].pk)
                disable_module(space, "machines.integrations.offline_cache")
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=1) as worker:
        def sign_after_switch(*args, **kwargs):
            worker.submit(switch_off).result(timeout=10)
            return original(*args, **kwargs)

        monkeypatch.setattr(services_adapter_offline, "sign", sign_after_switch)
        response = signed_get(case, route, args, query)

    assert (response.status_code, response.json().get("code")) == (404, "not_found"), response.content
    assert not AdapterAccessCache.objects.filter(binding_id=case["binding_id"]).exists()
    assert not AuditLog.objects.filter(makerspace=case["space"], action="devices.adapter_access_cache_issued").exists()
