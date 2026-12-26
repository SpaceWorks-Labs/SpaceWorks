"""File delivery, admission, storage release and cross-space maintenance regressions."""
from dataclasses import replace
from datetime import date, timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote
from uuid import uuid4

import pytest
from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.evidence.storage import StorageUnavailable
from tests.modules.switch_matrix_object_helpers import response_pair

pytestmark = pytest.mark.django_db(transaction=True)


def result(response, status, code=None):
    assert response_pair(response) == (status, code), getattr(response, "data", None)
    return getattr(response, "data", None)


def download_signer(monkeypatch, module):
    signer = Mock()
    signer.generate_presigned_url.return_value = "https://downloads.example.test/signed"
    monkeypatch.setattr(module, "_public_client", lambda: signer)
    return signer


def signed_as(signer, mime, filename):
    params = signer.generate_presigned_url.call_args.kwargs["Params"]
    assert params["ResponseContentType"] == mime
    assert params["ResponseContentDisposition"] == f'attachment; filename="{filename}"'


@pytest.mark.parametrize("extension,declared,served", [
    ("amf", "text/xml", "application/octet-stream"),
    ("pdf", "application/pdf", "application/pdf"),
])
def test_machine_and_both_type_document_urls_sign_a_named_attachment(extension, declared, served, monkeypatch):
    from apps.machines import storage
    from apps.machines.models import MachineDocument
    from apps.machines.models_type_setup import MachineTypeDocument
    from tests.machines.route_support_cx11b_g2 import personal, world
    from tests.rbac_f6_helpers import community_member

    w = world(False)
    signer = download_signer(monkeypatch, storage)
    key = storage.machine_object_key(w.space.pk, extension)
    filename = f"Valve guide.{extension}"
    document = MachineDocument.objects.create(
        machine=w.machine, doc_type="manual", object_key=key, original_filename=filename,
        content_type=declared, size_bytes=31, uploaded_by=w.actor,
    )
    type_doc = MachineTypeDocument.objects.create(
        makerspace=w.space, machine_type=w.machine_type, title="Valve guide", member_visible=True,
        object_key=storage.machine_object_key(w.space.pk, extension), original_filename=filename,
        content_type=declared, size_bytes=31,
    )
    reader = personal(community_member(w.space, "fx-t-guide-reader").user, w.space, False)
    for client, route, args in (
        (w.client, "admin-machine-document-url", [document.pk]),
        (w.client, "machine-type-document-detail", [w.space.pk, w.machine_type.pk, type_doc.pk]),
        (reader, "member-machine-type-document-url", [type_doc.pk]),
    ):
        assert result(client.get(reverse(route, args=args)), 200)["url"] == signer.generate_presigned_url.return_value
        signed_as(signer, served, filename)


@pytest.mark.parametrize("original_name", ["Inspection.amf", None])
def test_maintenance_finalize_and_download_preserve_filename(original_name, monkeypatch):
    from apps.maintenance import storage
    from apps.maintenance.models import MaintenanceLog
    from tests.machines.route_support_cx11b_g2 import world

    w = world(False)
    log = MaintenanceLog.objects.create(machine=w.machine, summary="Inspection", performed_by=w.actor)
    key = storage.log_document_object_key(w.space.pk, w.machine.pk, "amf")
    monkeypatch.setattr(storage, "finalize_upload", Mock())
    monkeypatch.setattr(storage, "validate_log_document_object",
                        Mock(return_value=storage.LogDocumentValidationResult(size=31, content_type="text/xml")))
    signer = download_signer(monkeypatch, storage)
    body = {"object_key": key}
    if original_name is not None:
        body["original_filename"] = original_name
    final = result(w.client.post(reverse("admin-maintenance-log-document-finalize", args=[log.pk]),
                                 body, format="json"), 201)
    filename = original_name or f"maintenance-log-{log.pk}-doc-{final['id']}.amf"
    assert (final["original_filename"], final["content_type"]) == (filename, "text/xml")
    result(w.client.get(reverse("admin-maintenance-log-document-url", args=[final["id"]])), 200)
    signed_as(signer, "application/octet-stream", filename)


@pytest.mark.parametrize("public", [False, True])
def test_project_download_exposes_utf8_filename_to_allowed_origin(public, settings, monkeypatch):
    from rest_framework.test import APIClient
    from apps.events.submissions import api_runtime
    from tests.events.test_asset_reads_cx11a_a4 import ready_asset
    from tests.events.test_submission_commands_cx11a_a4 import submission_world
    from tests.makerspaces.test_membership_switch_gaps_cx11a import member_client

    origin = "https://ui.example.test"
    settings.CORS_ALLOWED_ORIGINS = [origin]
    space, _, _, rows = submission_world(False)
    asset, data = ready_asset(rows)
    asset.original_filename = "gabarit-?querre.pdf"
    type(asset).objects.filter(pk=asset.pk).update(original_filename=asset.original_filename)
    runtime = api_runtime.runtime()
    monkeypatch.setattr(api_runtime, "_runtime", replace(runtime,
        storage_reader=lambda locator, *, start, length, timeout_seconds: data[start:start + length]))
    event = rows["event"]
    client = member_client(rows["membership"].user, False)
    route = "events-programme-member-assets-download"
    kwargs = {"makerspace_id": space.pk, "pk": event.pk, "asset_id": asset.pk}
    if public:
        type(event).objects.filter(pk=event.pk).update(page_state="live", is_public=True)
        snapshot = rows["snapshot"]
        apps.get_model("events", "SnapshotAsset").objects.create(snapshot=snapshot, asset=asset, public_requested=True)
        consent = apps.get_model("events", "GalleryConsent").objects.get(team=rows["team"])
        apps.get_model("events", "GalleryConsentItem").objects.create(
            consent=consent, asset=asset, active=True, generation=1,
        )
        publication = apps.get_model("events", "GalleryPublication").objects.create(
            event=event, published_at=timezone.now(),
        )
        entry = apps.get_model("events", "GalleryEntry").objects.create(
            event=event, publication=publication, snapshot=snapshot, title="Project",
            description="Public file", metadata_generation=consent.metadata_generation,
        )
        item = apps.get_model("events", "GalleryEntryAsset").objects.create(
            entry=entry, asset=asset, consent_generation=1,
        )
        client = APIClient()
        route = "events-programme-public-gallery-assets"
        kwargs = {"public_token": event.public_token, "public_asset_id": item.public_id}

    response = client.get(reverse(route, kwargs=kwargs), HTTP_ORIGIN=origin)
    result(response, 200)
    assert response["Access-Control-Allow-Origin"] == origin
    assert "content-disposition" in response["Access-Control-Expose-Headers"].lower()
    assert "filename*=UTF-8''" + quote(asset.original_filename) in response["Content-Disposition"]
    assert b"".join(response.streaming_content) == data


def test_receipt_and_report_signers_force_type_and_readable_names(monkeypatch):
    from apps.evidence import storage as evidence
    from apps.operations.report_delivery_storage import signed_download_url
    from apps.procurement import storage as procurement
    from apps.warranty import storage as warranty

    for storage, key, name, mime in (
        (warranty, "warranty/3/random.jpg", "Supplier bill", "image/jpeg"),
        (procurement, "procurement/3/random.jfif", "procurement-receipt-4", "image/jpeg"),
    ):
        signer = download_signer(monkeypatch, storage)
        monkeypatch.setattr(storage, "_client", lambda: signer)
        storage.presigned_get_url(key, filename=name)
        signed_as(signer, mime, f"{name}.{key.rsplit('.', 1)[-1]}")

    signer = download_signer(monkeypatch, evidence)
    monkeypatch.setattr(evidence, "_client", lambda: signer)
    evidence.presigned_get_url("evidence/3/receipt/opaque", filename="receipt-8", content_type="application/pdf")
    signed_as(signer, "application/pdf", "receipt-8.pdf")
    signed_download_url("reports/3/inventory-utilization/random.csv", date(2026, 12, 14))
    signed_as(signer, "text/csv", "inventory-utilization-20261214.csv")


def test_ready_timelapse_signs_a_named_mp4(monkeypatch):
    from apps.devices.models import AdapterArtifact
    from apps.devices.services_adapter_artifacts import _signed
    from apps.machines import service_storage
    from tests.parity_0120.adapter_api.adapter_case import adapter_case

    case = adapter_case("fx-t-timelapse", caps=("status", "artifact.upload"))
    clip = AdapterArtifact.objects.create(
        makerspace=case["space"], binding_id=case["binding_id"], size_bytes=31, kind="timelapse",
        content_type="video/mp4", object_key="adapter-artifacts/opaque", operation_id=uuid4(),
        expires_at=timezone.now() + timedelta(days=1), status="ready",
    )
    signer = download_signer(monkeypatch, service_storage)
    assert _signed(clip)["url"] == signer.generate_presigned_url.return_value
    signed_as(signer, "video/mp4", f"timelapse-{clip.pk}.mp4")


@pytest.mark.parametrize("declared", ["image/pjpeg", "image/jpg", ""])
def test_legacy_uploads_bind_jpeg_and_validate_uploaded_bytes(declared, monkeypatch):
    from apps.evidence.serializers import EvidenceUrlRequestSerializer
    from apps.machines import storage as machine
    from apps.machines.print_uploads import validate_print_upload
    from apps.maintenance import storage as maintenance
    from apps.procurement import storage as procurement
    from apps.warranty import storage as warranty

    from PIL import Image

    stream = BytesIO()
    Image.new("RGB", (2, 2)).save(stream, format="JPEG")
    jpeg = stream.getvalue()
    for driver, validator in (
        (machine, machine.validate_machine_object), (maintenance, maintenance.validate_log_document_object),
        (procurement, procurement.validate_receipt_object), (warranty, warranty.validate_warranty_object),
    ):
        assert driver.ext_for(declared, "manual.jpg") == "jpg"
        stored_type = driver.canonical_mime(declared, "manual.jpg")
        assert stored_type == "image/jpeg"
        provider = Mock()
        provider.get_object.return_value = {"ContentType": stored_type, "Body": BytesIO(jpeg)}
        provider.head_object.return_value = {"ContentLength": len(jpeg)}
        monkeypatch.setattr(driver, "_client", lambda: provider)
        assert validator("files/random.jpg").content_type == "image/jpeg"
    assert validate_print_upload("screenshot", "manual.jpg", declared) == "image/jpeg"
    if declared:
        upload = EvidenceUrlRequestSerializer(data={"content_type": declared, "evidence_type": "issue"})
        assert upload.is_valid(), upload.errors
        assert upload.validated_data["content_type"] == "image/jpeg"


def test_machine_maintenance_warranty_and_receipt_puts_sign_canonical_mime(settings, monkeypatch):
    from apps.machines import storage as machine
    from apps.maintenance import storage as maintenance
    from apps.maintenance.models import MaintenanceLog
    from apps.procurement import storage as procurement
    from apps.procurement.models import ToBuyItem
    from apps.warranty import storage as warranty
    from apps.warranty.models import Warranty
    from tests.cloud.storage.presign_stubs import stub_contract
    from tests.cloud.storage.test_contracts import contract
    from tests.machines.route_support_cx11b_g2 import world

    settings.STORAGE_PRESIGN_METHOD = "auto"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    stub_contract(monkeypatch, contract(max_object_bytes=32), methods=["put"])
    w = world(False)
    log = MaintenanceLog.objects.create(machine=w.machine, summary="Inspection", performed_by=w.actor)
    warranty_row = Warranty.objects.create(makerspace=w.space, machine=w.machine)
    item = ToBuyItem.objects.create(makerspace=w.space, name="Parts", kind="hardware")
    for storage, route, pk, expected_status in (
        (machine, "admin-machine-document-presign", w.machine.pk, 201),
        (maintenance, "admin-maintenance-log-document-presign", log.pk, 200),
        (warranty, "admin-warranty-document-presign", warranty_row.pk, 201),
        (procurement, "procurement:to-buy-receipt-presign", item.pk, 201),
    ):
        provider = download_signer(monkeypatch, storage)
        provider.meta.endpoint_url = "https://storage.example.test"
        monkeypatch.setattr(storage, "_client", lambda: provider)
        upload = result(w.client.post(reverse(route, args=[pk]), {
            "filename": "upload.jpg", "content_type": "image/pjpeg", "size": 12,
        }, format="json"), expected_status)
        assert upload["upload"]["headers"] == {"Content-Type": "image/jpeg", "Content-Length": "12"}
        signed = provider.generate_presigned_url.call_args.kwargs["Params"]
        assert (signed["ContentType"], signed["ContentLength"]) == ("image/jpeg", 12)


@pytest.mark.parametrize("filename,declared", [
    ("cover.jfif", "image/jpeg"), ("cover.jpe", "image/jpeg"),
    ("cover.jpg", "image/jpg"), ("cover.jpg", "image/pjpeg"), ("cover.jfif", ""),
])
def test_event_cover_accepts_windows_jpeg_names_and_signs_canonical_type(filename, declared, settings, monkeypatch):
    from tests.events.test_cover_presign_transport_cx7_r7 import configured_world

    _, _, client, url, _, _, _ = configured_world("event", "put", settings, monkeypatch)
    upload = result(client.post(url, {"filename": filename, "content_type": declared, "size": 4}, format="json"), 201)
    assert upload["object_key"].endswith(".jpg")
    assert upload["headers"] == {"Content-Type": "image/jpeg", "Content-Length": "4"}


def test_recording_put_is_size_bound_and_retry_cannot_extend_expiry(settings, monkeypatch):
    from apps.devices.models import AdapterWatch
    from apps.devices.services_adapter_recording import adapter_media_bytes, purge_recordings
    from apps.evidence import storage
    from apps.makerspaces.storage_reservations import reserved_bytes
    from tests.cloud.storage.presign_stubs import stub_contract
    from tests.cloud.storage.test_contracts import contract
    from tests.parity_0120.adapter_api.test_media_label_notify import watching

    settings.STORAGE_PRESIGN_METHOD = "auto"
    settings.SPACEWORKS_DEPLOYMENT_PROFILE = "full"
    settings.SPACEWORKS_DEPLOYMENT_MODE = "host"
    provider = download_signer(monkeypatch, storage)
    provider.meta.endpoint_url = "https://storage.example.test"
    monkeypatch.setattr(storage, "_client", lambda: provider)
    stub_contract(monkeypatch, contract(max_object_bytes=32), methods=["put"])
    case, opened = watching("fx-t-recording", record=True)
    watch_id = result(opened, 201)["id"]
    route = f"media/{watch_id}/recording"
    sim, space = case["sim"], case["space"]
    result(sim.post(route, {"content_type": "video/mp4"}), 400, "invalid_payload")
    data = {"content_type": "video/mp4", "size_bytes": 12}
    made = result(sim.post(route, data), 201)
    assert (made["method"], made["headers"]) == ("PUT", {"Content-Type": "video/mp4", "Content-Length": "12"})
    assert provider.generate_presigned_url.call_args.kwargs["Params"]["ContentLength"] == 12
    watch = AdapterWatch.objects.get(pk=watch_id)
    expiry = watch.recording_expires_at
    result(sim.post(route, data), 409, "recording_already_requested")
    watch.refresh_from_db()
    assert watch.recording_expires_at == expiry
    assert reserved_bytes(space) == adapter_media_bytes(space) == 12
    assert AuditLog.objects.filter(action="devices.adapter_watch_recording_stored", makerspace=space).count() == 1
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", Mock())
    assert purge_recordings(now=expiry, space_id=space.pk) == 1
    assert reserved_bytes(space) == adapter_media_bytes(space) == 0


@pytest.mark.parametrize("limit,status,code", [
    ("storage", 400, "upload_limit"), ("adapter_media_bytes", 409, "adapter_media_bytes_quota_reached"),
])
def test_recording_quota_refuses_before_signing(limit, status, code, monkeypatch):
    from apps.devices.models import AdapterWatch
    from tests.parity_0120.adapter_api.test_media_label_notify import watching

    case, opened = watching("fx-t-recording-limit", record=True)
    space = case["space"]
    space.resource_limit_overrides = {limit: 8}
    space.save(update_fields=["resource_limit_overrides"])
    provider = Mock()
    monkeypatch.setattr("apps.devices.services_adapter_recording._presign", provider)
    watch_id = result(opened, 201)["id"]
    result(case["sim"].post(f"media/{watch_id}/recording", {"content_type": "video/webm", "size_bytes": 12}),
           status, code)
    provider.assert_not_called()
    assert AdapterWatch.objects.get(pk=watch_id).recording_key == ""


@pytest.mark.parametrize("kind", ["warranty", "procurement"])
@pytest.mark.parametrize("cascade", [False, True])
@pytest.mark.parametrize("removed", [True, False], ids=["removed", "unconfirmed"])
def test_document_delete_releases_storage_once_and_audits_provider_failure(removed, kind, cascade, monkeypatch):
    from apps.procurement import storage as procurement_storage
    from apps.procurement.models import ToBuyItem, ToBuyReceipt
    from apps.warranty import storage as warranty_storage
    from apps.warranty.models import Warranty, WarrantyDocument
    from tests.machines.route_support_cx11b_g2 import world

    w = world(False)
    if kind == "warranty":
        parent = Warranty.objects.create(makerspace=w.space, machine=w.machine)
        row = WarrantyDocument.objects.create(
            warranty=parent, object_key=f"warranty/{w.space.pk}/a.pdf", size_bytes=12,
            original_filename="bill.pdf", content_type="application/pdf",
        )
        route, storage, action = "admin-warranty-document-detail", warranty_storage, "warranty.document_delete_failed"
    else:
        parent = ToBuyItem.objects.create(makerspace=w.space, name="Parts", kind="hardware")
        row = ToBuyReceipt.objects.create(to_buy_item=parent, object_key=f"procurement/{w.space.pk}/a.pdf",
                                          size_bytes=12)
        route, storage, action = "procurement:to-buy-receipt-detail", procurement_storage, "procurement.receipt_delete_failed"
    w.space.storage_bytes_used = 17
    w.space.save(update_fields=["storage_bytes_used"])
    remove = Mock(return_value=removed)
    monkeypatch.setattr(storage, "delete_object", remove)
    row_id, key = row.pk, row.object_key
    if cascade:
        parent.delete()
    else:
        result(w.client.delete(reverse(route, args=[row_id])), 204)
    w.space.refresh_from_db()
    remove.assert_called_once_with(key)
    failures = AuditLog.objects.filter(action=action, makerspace=w.space)
    if removed:
        assert w.space.storage_bytes_used == 5 and not failures.exists()
        return
    assert w.space.storage_bytes_used == 17  # the file may still be there, so its bytes still count
    failure = failures.get()
    assert (failure.target_id, failure.meta["size_bytes"]) == (str(row_id), 12)


@pytest.mark.parametrize("open_kind", ["issue", "work_order"])
def test_asset_move_refuses_open_maintenance_and_deactivates_source_schedule(open_kind):
    from apps.maintenance.models import IssueReport, SubjectMaintenanceSchedule, WorkOrder
    from tests.test_qr_asset_move_core import _move_payload, _move_response, _move_setup

    source, destination, actor, product, asset, qr = _move_setup("fx-t-maintenance-move")
    subject = {"makerspace": source, "asset": asset, "subject_type": "inventory_asset"}
    schedule = SubjectMaintenanceSchedule.objects.create(
        **subject, description="Inspect", interval_days=30, next_due=date(2027, 1, 1),
    )
    if open_kind == "issue":
        row = IssueReport.objects.create(**subject, product=product, title="Repair", area="inventory", source="staff")
        state_field, closed = "state", IssueReport.State.CLOSED
    else:
        row = WorkOrder.objects.create(**subject, title="Repair")
        state_field, closed = "status", WorkOrder.Status.DONE
    body = _move_payload(asset, destination)
    result(_move_response(actor, qr, body), 409, "asset_has_open_maintenance")
    asset.refresh_from_db()
    qr.refresh_from_db()
    schedule.refresh_from_db()
    assert (asset.makerspace_id, qr.makerspace_id, schedule.is_active) == (source.pk, source.pk, True)
    type(row).objects.filter(pk=row.pk).update(**{state_field: closed})
    result(_move_response(actor, qr, body), 200)
    schedule.refresh_from_db()
    row.refresh_from_db()
    assert (schedule.makerspace_id, schedule.is_active, row.makerspace_id) == (source.pk, False, source.pk)
    audit = AuditLog.objects.get(action="inventory.asset_moved_makerspace", target_id=str(asset.pk))
    assert audit.meta["deactivated_maintenance_schedule_ids"] == [schedule.pk]


@pytest.mark.parametrize("kind", ["artifact", "recording"])
def test_retention_past_200_provider_failures_still_reaches_healthy_media(kind, monkeypatch):
    from apps.devices.models import AdapterArtifact, AdapterWatch
    from apps.devices.services_adapter_artifacts import purge_expired
    from apps.devices.services_adapter_recording import purge_recordings
    from tests.parity_0120.adapter_api.adapter_case import adapter_case

    case = adapter_case("fx-t-retention", caps=("status", "artifact.upload", "media.stream"))
    now = timezone.now()
    common = {"makerspace": case["space"], "binding_id": case["binding_id"]}
    for index in range(202):
        due = now - timedelta(hours=5) if index < 201 else now - timedelta(hours=1)
        if kind == "artifact":
            row = AdapterArtifact.objects.create(
                **common, operation_id=uuid4(), kind="timelapse", content_type="video/mp4", size_bytes=5,
                object_key=f"adapter-artifacts/{case['space'].pk}/{index}", expires_at=due, status="ready",
                created_at=due if index < 201 else due - timedelta(days=1),
            )
        else:
            row = AdapterWatch.objects.create(
                **common, expires_at=due, recording_expires_at=due, record=True,
                recording_key=f"adapter-recordings/{case['space'].pk}/{index}", recording_size_bytes=5,
            )

    def delete(key):
        if not key.endswith("/201"):
            raise StorageUnavailable

    remover = Mock(side_effect=delete)
    monkeypatch.setattr("apps.machines.service_storage.purge_upload", remover)
    sweep = purge_expired if kind == "artifact" else purge_recordings
    action = f"devices.adapter_{'watch_recording' if kind == 'recording' else kind}_purge_failed"
    # One run tries 200 rows. The healthy row is reached by the next one: failed rows wait behind it.
    assert sweep(now=now, space_id=case["space"].pk) == 0
    later = now + timedelta(minutes=1)
    assert sweep(now=later, space_id=case["space"].pk) == 1
    row.refresh_from_db()
    assert (row.purged_at if kind == "artifact" else row.recording_purged_at) == later
    assert AuditLog.objects.filter(action=action, makerspace=case["space"]).count() == 201
    assert sweep(now=later + timedelta(seconds=1), space_id=case["space"].pk) == 0
    assert remover.call_count == 202
    # A daily run finds every failed row due again; a new row must still not queue behind them.
    tomorrow = now + timedelta(days=1)
    if kind == "artifact":
        fresh = AdapterArtifact.objects.create(
            **common, operation_id=uuid4(), kind="timelapse", content_type="video/mp4", size_bytes=5,
            object_key=f"adapter-artifacts/{case['space'].pk}/new/201", expires_at=now, status="ready",
            created_at=now,
        )
    else:
        fresh = AdapterWatch.objects.create(
            **common, expires_at=now, recording_expires_at=now, record=True,
            recording_key=f"adapter-recordings/{case['space'].pk}/new/201", recording_size_bytes=5,
        )
    assert sweep(now=tomorrow, space_id=case["space"].pk) == 1
    fresh.refresh_from_db()
    assert (fresh.purged_at if kind == "artifact" else fresh.recording_purged_at) == tomorrow
    assert remover.call_count == 402
    assert AuditLog.objects.filter(action=action, makerspace=case["space"]).count() == 201


def test_warranty_audit_can_reconstruct_expiry_and_document_changes(monkeypatch):
    from apps.warranty import services, storage
    from tests.machines.route_support_cx11b_g2 import world

    w = world(False)
    row, _ = services.upsert_warranty(w.actor, machine=w.machine, data={
        "purchased_on": date(2026, 12, 14), "warranty_expires_on": date(2027, 12, 14),
    })
    services.upsert_warranty(w.actor, machine=w.machine, data={"warranty_expires_on": date(2028, 12, 14)})
    changed = AuditLog.objects.get(action="warranty.updated", target_id=str(row.pk))
    assert changed.meta["changed"] == {"warranty_expires_on": ["2027-12-14", "2028-12-14"]}
    monkeypatch.setattr(storage, "finalize_upload", Mock(return_value=21))
    monkeypatch.setattr(storage, "validate_warranty_object",
                        Mock(return_value=storage.WarrantyObjectValidationResult(size=21, content_type="application/pdf")))
    monkeypatch.setattr(storage, "delete_object", Mock(return_value=True))
    doc = services.finalize_document(w.actor, row, {
        "original_filename": "bill.pdf", "object_key": f"warranty/{w.space.pk}/test.pdf",
    })
    doc_id = doc.pk
    services.delete_document(w.actor, doc)
    for action in ("warranty.document_added", "warranty.document_removed"):
        event = AuditLog.objects.get(action=action, target_id=str(doc_id))
        assert event.meta == {"document_id": doc_id, "size_bytes": 21, "content_type": "application/pdf"}


def test_booking_clone_idempotency_replays_before_copy_or_charge(monkeypatch):
    from apps.bookings.models import BookableSpace
    from tests.bookings.test_staff_tools_clone import cover
    from tests.bookings.test_staff_tools_helpers import client_for, url, world

    w = world(monkeypatch)
    _, _, copied, _ = cover(monkeypatch, w)
    client = client_for(w.actor)
    headers = {"HTTP_IDEMPOTENCY_KEY": "clone-retry"}
    clone_url = url(w, "clone")
    before = BookableSpace.objects.filter(makerspace=w.tenant).count()
    first = result(client.post(clone_url, {}, format="json", **headers), 201)
    repeat = result(client.post(clone_url, {}, format="json", **headers), 201)
    assert first["id"] == repeat["id"]
    result(client.post(clone_url, {"copy_booking_rules": True}, format="json", **headers),
           409, "idempotency_key_reused")
    assert BookableSpace.objects.filter(makerspace=w.tenant).count() == before + 1
    assert AuditLog.objects.filter(action="booking.space_cloned", makerspace=w.tenant).count() == 1
    assert copied.call_count == 1
    w.tenant.refresh_from_db()
    assert w.tenant.storage_bytes_used == 123
