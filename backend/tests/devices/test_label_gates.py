import json
from uuid import uuid4

import pytest
from django.test import RequestFactory
from django.urls import resolve, reverse
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient

from apps.audit.models import AuditLog
from apps.devices.checks import check_device_route_registry
from apps.devices.models import LabelPrintCommand, LabelPrintResult
from apps.makerspaces.origin_scope_routes import request_route_targets
from tests.devices.helpers import signed_headers
from tests.devices.helpers_labels import label_case, signed_call, staff_path
from tests.module_helpers import disable_module
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("key", ["devices", "qr_print_batches"])
def test_module_off_returns_400_on_staff_content_and_results(key):
    case = label_case(f"label-module-{key}", acknowledged=True)
    disable_module(case["space"], key)
    response = case["client"].post(staff_path(case),
        {"device_id": str(case["device"].pk), "request_id": str(uuid4())}, format="json")
    assert response.status_code == 404
    assert signed_call(case, "devices:device-label-command-content", method="GET").status_code == 404
    assert signed_call(case, "devices:device-label-command-result", body={"operation_id": str(uuid4()),
        "outcome": "succeeded", "result_code": "ok"}).status_code == 404
    assert LabelPrintCommand.objects.count() == 1 and not LabelPrintResult.objects.exists()


def test_disabled_label_adapter_is_cancelled_by_generic_poll_and_never_resurrects():
    case = label_case("label-module-cancel", sent=True)
    path = reverse("devices:device-command-lease")

    def poll():
        device = case["device"]
        body = b"{}"
        headers = signed_headers(device.pk, device.key_version, case["private"], target=path, body=body)
        response = APIClient().post(path, data=body, content_type="application/json", **headers)
        assert (response.status_code, response.json()) == (200, {"command": None})

    disable_module(case["space"], "qr_print_batches")
    poll()
    case["label"].refresh_from_db()
    command = case["label"].command
    assert (command.status, command.last_error_code, command.attempts) == ("cancelled", "target_unavailable", 0)
    audit = AuditLog.objects.filter(makerspace=case["space"], action="devices.label_command_failed")
    assert audit.count() == 1
    case["space"].enabled_modules = sorted(set(case["space"].enabled_modules) | {"qr_print_batches"})
    case["space"].save(update_fields=["enabled_modules"])
    poll()
    assert audit.count() == 1


@pytest.mark.parametrize("archived", [False, True])
@pytest.mark.parametrize("acknowledged", [False, True])
def test_generic_ack_cancels_module_disabled_label_and_conceals_archived_batch(archived, acknowledged):
    from apps.devices.services_commands import lease_command

    case = label_case("label-ack-module", sent=True)
    command_id = case["label"].command_id
    lease = lease_command(case["principal"])
    assert lease["command_id"] == command_id
    body = {"lease_token": lease["lease_token"]}
    if acknowledged:
        first = signed_call(case, "devices:device-command-ack", pk=command_id, body=body)
        assert (first.status_code, first.data.get("code"), first.data["status"]) == (200, None, "acknowledged")
    space = case["space"]
    enabled_modules, enabled_features = list(space.enabled_modules), list(space.enabled_features)
    disable_module(space, "qr_print_batches")
    if archived:
        batch = case["batch"]
        batch.status = "archived"
        batch.save(update_fields=["status"])
    audits = AuditLog.objects.filter(makerspace=case["space"])
    audit_count = audits.count()
    response = signed_call(case, "devices:device-command-ack", pk=command_id, body=body)
    case["label"].refresh_from_db()
    command = case["label"].command
    audit = AuditLog.objects.filter(makerspace=case["space"], action="devices.label_command_failed",
                                    meta__command_id=str(command_id))
    if archived and acknowledged:
        # A completed acknowledgement replays for an archived batch: the stored answer and no effect.
        assert (response.status_code, response.data.get("code"), response.content) == (200, None, first.content)
        assert (command.status, case["label"].result, audit.count()) == ("acknowledged", "pending", 0)
    elif archived:
        unknown = signed_call(case, "devices:device-command-ack", pk=uuid4(), body=body)
        assert (unknown.status_code, unknown.data.get("code")) == (404, "not_found")
        assert (response.status_code, response.data.get("code"), response.content) == (404, "not_found", unknown.content)
        assert (command.status, case["label"].result, audit.count()) == (
            "acknowledged" if acknowledged else "leased", "pending", 0)
    elif acknowledged:
        # An exact replay is answered as before and writes nothing, like a printer job's.
        assert (response.status_code, response.data.get("code"), response.content) == (200, None, first.content)
        assert (command.status, case["label"].result, audits.count()) == ("acknowledged", "pending", audit_count)
        space.enabled_modules, space.enabled_features = enabled_modules, enabled_features
        space.save(update_fields=["enabled_modules", "enabled_features"])
        replay = signed_call(case, "devices:device-command-ack", pk=command_id, body=body)
        assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
        assert audits.count() == audit_count
    else:
        assert (response.status_code, response.data.get("code")) == (409, "printer_conflict")
        assert (command.status, command.last_error_code, command.lease_token_digest) == (
            "cancelled", "target_unavailable", None)
        assert (case["label"].result, audit.count()) == ("failed", 1)


@pytest.mark.parametrize("acknowledged", [False, True])
def test_generic_printer_ack_only_cancels_an_unacknowledged_job_when_its_module_goes_off(acknowledged):
    from apps.devices.services_commands import lease_command
    from tests.devices.printer_helpers import printer_case, result_payload, signed_post

    case = printer_case("printer-ack-module")
    job = case["job"]
    lease = lease_command(case["principal"])
    assert lease["command_id"] == job.command_id
    path = reverse("devices:device-command-ack", args=[job.command_id])
    body = {"lease_token": lease["lease_token"]}
    if acknowledged:
        first = signed_post(case, path, body)
        assert (first.status_code, first.data.get("code"), first.data["status"]) == (200, None, "acknowledged")
    space = case["space"]
    enabled_modules, enabled_features = list(space.enabled_modules), list(space.enabled_features)
    disable_module(space, "machine_service")
    audits = AuditLog.objects.filter(makerspace=space)
    audit_count = audits.count()
    response = signed_post(case, path, body)
    job.refresh_from_db()
    if acknowledged:
        assert (response.status_code, response.data.get("code"), response.content) == (200, None, first.content)
        assert (job.state, job.command.status, job.command.last_error_code) == ("awaiting", "acknowledged", "")
        assert (job.reported_at, audits.count()) == (None, audit_count)
        space.enabled_modules = enabled_modules
        space.enabled_features = enabled_features
        space.save(update_fields=["enabled_modules", "enabled_features"])
        result = signed_post(case, reverse("devices:device-printer-job-result", args=[job.pk]), result_payload(case))
        assert (result.status_code, result.data.get("code"), result.data["state"]) == (200, None, "needs_review")
        job.refresh_from_db()
        assert job.state == "needs_review" and job.reported_at is not None
        return

    assert (response.status_code, response.data.get("code")) == (409, "printer_conflict")
    assert (job.state, job.command.status, job.command.last_error_code) == (
        "cancelled", "cancelled", "target_unavailable")
    audit = AuditLog.objects.get(makerspace=case["space"], action="devices.printer_job_cancelled",
                                 meta__command_id=str(job.command_id))
    assert (audit.actor_id, audit.meta["outcome"]) == (None, "target_unavailable")


def test_disabled_ack_replay_does_not_cancel_a_completed_label():
    from apps.devices.services_commands import lease_command

    case = label_case("label-complete-ack-module", sent=True)
    command_id = case["label"].command_id
    lease = lease_command(case["principal"])
    ack = {"lease_token": lease["lease_token"]}
    first = signed_call(case, "devices:device-command-ack", pk=command_id, body=ack)
    assert (first.status_code, first.data.get("code")) == (200, None)
    result = signed_call(case, "devices:device-label-command-result", body={
        "operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok",
    })
    assert (result.status_code, result.data.get("code")) == (200, None)
    disable_module(case["space"], "qr_print_batches")
    audits = AuditLog.objects.filter(makerspace=case["space"])
    audit_count = audits.count()
    replay = signed_call(case, "devices:device-command-ack", pk=command_id, body=ack)
    assert (replay.status_code, replay.data.get("code"), replay.content) == (200, None, first.content)
    assert audits.count() == audit_count
    case["label"].refresh_from_db()
    assert (case["label"].result, case["label"].command.status) == ("succeeded", "acknowledged")
    assert LabelPrintResult.objects.filter(label_command=case["label"], outcome="succeeded").count() == 1


def test_source_gate_refuses_all_label_writes_without_creating_receipts():
    case = label_case("label-source-gate", acknowledged=True)
    close_gate(case["space"], make_actor("label-source-gate"))
    response = case["client"].post(staff_path(case),
        {"device_id": str(case["device"].pk), "request_id": str(uuid4())}, format="json")
    assert response.status_code == 423
    assert signed_call(case, "devices:device-label-command-content", method="GET").status_code == 423
    result = signed_call(case, "devices:device-label-command-result", body={"operation_id": str(uuid4()),
        "outcome": "succeeded", "result_code": "ok"})
    assert (result.status_code, result.json()["code"]) == (423, "tenant_migration_quiesced"), result.content
    assert not LabelPrintResult.objects.exists()


def test_frozen_label_result_conceals_the_label_from_a_foreign_device():
    case = label_case("label-source-gate-target", acknowledged=True)
    foreign = label_case("label-source-gate-foreign")
    close_gate(case["space"], make_actor("label-source-gate-target"))
    device = foreign["device"]
    client = APIClient(HTTP_X_REQUEST_ID="label-gate-concealment")
    body = json.dumps({"operation_id": str(uuid4()), "outcome": "succeeded", "result_code": "ok"}).encode("utf-8")

    def post_result(pk):
        path = reverse("devices:device-label-command-result", args=[pk])
        headers = signed_headers(device.pk, device.key_version, foreign["private"], target=path, body=body)
        return client.post(path, data=body, content_type="application/json", **headers)

    missing = post_result(uuid4())
    refused = post_result(case["label"].pk)
    assert (missing.status_code, missing.json()["code"]) == (404, "not_found"), missing.content
    assert (refused.status_code, refused.json()["code"]) == (404, "not_found"), refused.content
    assert refused.content == missing.content
    assert dict(refused.headers) == dict(missing.headers)
    assert not LabelPrintResult.objects.exists()


def test_staff_origin_scope_reads_batch_pk_and_device_registry_is_exact():
    case = label_case("label-origin")
    request = RequestFactory().get(staff_path(case))
    request.resolver_match = resolve(staff_path(case))
    _name, targets, invalid, recognized = request_route_targets(request)
    assert targets == {case["space"].pk} and recognized and not invalid
    assert check_device_route_registry(app_configs=None) == []


def test_openapi_documents_staff_send_signed_zip_and_idempotent_result():
    schema = SchemaGenerator().get_schema(public=True)
    staff = schema["paths"]["/api/v1/admin/qr-print-batches/{id}/label-commands"]
    content = schema["paths"]["/api/v1/device/label-commands/{id}/content"]["get"]
    result = schema["paths"]["/api/v1/device/label-commands/{id}/result"]["post"]
    assert {"get", "post"} <= set(staff)
    assert "application/zip" in content["responses"]["200"]["content"]
    assert result["requestBody"]["required"]
    for operation in [staff["post"], content, result]:
        assert {"400", "401", "403", "404", "409", "410", "423"} <= set(operation["responses"])
    assert content["security"] and result["security"]
