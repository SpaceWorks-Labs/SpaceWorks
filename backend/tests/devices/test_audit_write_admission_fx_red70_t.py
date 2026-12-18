"""Write admission for adapter disclosure receipts and integrated report refusals."""

import json

import pytest
from django.urls import resolve, reverse
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.audit.models import AuditLog
from apps.core import lock_order
from apps.devices.models import AdapterWatch, PrinterJob
from apps.devices.principal import DevicePrincipal
from apps.evidence.storage import StorageUnavailable
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.middleware import SourceMigrationGateMiddleware
from tests.devices.route_world_cx11b_g3 import artifact, world
from tests.devices.sim_agent import accepted_request, integrated_case, report_path
from tests.tenant_migration.source_gate_helpers import close_gate

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_devices, pytest.mark.area_audit]


def test_owner_watch_view_is_audited_under_admission_on_open_and_reuse():
    case = world(False)
    url = reverse("devices:member-adapter-watch-start", args=[case.job.pk])
    first = case.owner.post(url)
    second = case.owner.post(url)
    assert (first.status_code, first.data.get("code")) == (201, None)
    assert (second.status_code, second.data.get("code")) == (201, None)
    watch = AdapterWatch.objects.get(binding=case.binding, viewer=case.member)
    assert first.data["id"] == second.data["id"] == str(watch.pk)
    audits = AuditLog.objects.filter(makerspace=case.space, actor=case.member, meta__watch_id=str(watch.pk))
    assert audits.filter(action="devices.adapter_watch_started").count() == 1
    assert audits.filter(action="devices.adapter_watch_viewed", meta__service_request_id=case.job.pk).count() == 2
    assert lock_order._write_admission_observer.findings == []


@pytest.mark.parametrize("storage_available", [True, False])
def test_sensitive_staff_artifact_url_writes_its_view_receipt(monkeypatch, storage_available):
    case = world(False)
    row = artifact(case, "log_bundle")
    signed_url = "https://storage.example.test/audited-log"

    def presign(*args, **kwargs):
        if not storage_available:
            raise StorageUnavailable("unavailable")
        return signed_url

    monkeypatch.setattr("apps.machines.service_storage.presigned_download_url", presign)
    response = case.client.get(reverse("devices:admin-adapter-artifact-url", args=[row.pk]))
    expected = (200, None) if storage_available else (503, "storage_unavailable")
    assert (response.status_code, response.data.get("code")) == expected
    if storage_available:
        assert response.data == {"url": signed_url, "content_type": row.content_type, "kind": row.kind}
    receipt = AuditLog.objects.get(makerspace=case.space, action="devices.adapter_artifact_viewed")
    assert receipt.actor_id == case.actor.pk
    assert receipt.meta["artifact_id"] == str(row.pk)
    assert lock_order._write_admission_observer.findings == []


def test_frozen_staff_artifact_read_refuses_before_signing(monkeypatch):
    case = world(False)
    row = artifact(case, "log_bundle")

    def must_not_presign(*args, **kwargs):
        pytest.fail("An unauditable disclosure must not sign an artifact URL")

    monkeypatch.setattr("apps.machines.service_storage.presigned_download_url", must_not_presign)
    close_gate(case.space, case.actor)
    response = case.client.get(reverse("devices:admin-adapter-artifact-url", args=[row.pk]))
    assert (response.status_code, response.json()["code"]) == (423, "tenant_migration_quiesced")
    assert not AuditLog.objects.filter(makerspace=case.space, action="devices.adapter_artifact_viewed").exists()
    assert lock_order._write_admission_observer.findings == []


@pytest.mark.parametrize("frozen", [False, True])
def test_integration_report_refusal_keeps_its_receipt_and_error(frozen):
    case = integrated_case("red70-refused")
    row = accepted_request(case)
    body = {"event": "started", "external_job_id": "refused-run"}
    if frozen:
        # Exercise the report service's refusal after transport authentication has completed.
        close_gate(case["space"], case["actor"])
        path = report_path(row.pk)
        request = APIRequestFactory().post(path, body, format="json")
        match = request.resolver_match = resolve(path)
        force_authenticate(request, user=DevicePrincipal.from_device(case["device"]))
        with pytest.raises(SourceMigrationGateClosed) as error:
            match.func(request, **match.kwargs)
        response = SourceMigrationGateMiddleware(None).process_exception(request, error.value)
        assert (response.status_code, json.loads(response.content)["code"]) == (423, "tenant_migration_quiesced")
    else:
        response = case["agent"].report(row.pk, **body)
        assert (response.status_code, response.data["code"]) == (409, "job_not_started")
    receipt = AuditLog.objects.get(makerspace=case["space"], action="machine_service.agent_report_refused")
    assert receipt.actor_id is None
    assert receipt.meta == {"device_id": str(case["device"].pk), "service_request_id": row.pk,
                            "event": "started", "code": "refused" if frozen else "job_not_started"}
    assert not PrinterJob.objects.filter(service_request=row).exists()
    assert lock_order._write_admission_observer.findings == []
