from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import Mock
from uuid import uuid4
from zipfile import ZipFile

import pytest
from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError
from django.db import DatabaseError
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.audit import services as audit
from apps.backup.host_readiness import HostReadinessError
from apps.boxes.models import QrCode
from apps.evidence.models import EvidencePhoto
from apps.inventory import public_image_storage
from apps.makerspaces import lifecycle_purge, purge_object_receipts
from apps.makerspaces.models import Makerspace, TenantPurgeObjectReceipt
from apps.operations.models import QrPrintBatch, QrPrintBatchItem
from apps.payments.models import Payment, Refund
from apps.payments.services_refunds import settle_refund
from apps.tenant_migration.preflight import SourcePreflightError, run_source_preflight
from apps.tenant_migration.object_storage import _receipt_reserved
from tests.encryption.conftest import enabled_encryption
from tests.p3_review8.conftest import image_store, png  # noqa: F401
from tests.purge_store_helpers import StoreClient
from tests.return_helpers import authenticated_client, make_member, make_product, make_space
from tests.tenant_migration.test_source_preflight import storage_modes
from tests.test_reports_ledger import _request_loan


@pytest.mark.parametrize("legacy", [False, True], ids=["private-staging", "legacy-public-staging"])
def test_bundled_storage_keeps_staging_private_and_promotes_validated_bytes(settings, legacy):
    settings.STORAGE_CAPABILITIES_FILE = ""
    key = f"items/1/{uuid4().hex}.png"
    bucket = settings.PUBLIC_IMAGE_BUCKET if legacy else settings.AWS_STORAGE_BUCKET_NAME
    staged = f"staging/{key}" if legacy else f"staging/public-images/{key}"
    final = {"Bucket": settings.PUBLIC_IMAGE_BUCKET, "Key": key}
    payload = png()
    client = public_image_storage._client()
    anonymous = public_image_storage.boto3.client(
        "s3", endpoint_url=settings.AWS_S3_ENDPOINT_URL,
        config=Config(signature_version=UNSIGNED, s3={"addressing_style": "path"}),
    )
    client.put_object(Bucket=bucket, Key=staged, Body=payload, ContentType="image/png")
    for get, error_code in ((anonymous.get_object, "AccessDenied"), (anonymous.head_object, "403")):
        with pytest.raises(ClientError) as refused:
            get(Bucket=bucket, Key=staged)
        assert refused.value.response["ResponseMetadata"]["HTTPStatusCode"] == 403
        assert refused.value.response["Error"]["Code"] == error_code
    assert public_image_storage.finalize_upload(key) == public_image_storage.FinalizeResult("ok", len(payload))
    body = anonymous.get_object(**final)["Body"]
    try:
        assert body.read() == payload
    finally:
        body.close()
    public_image_storage.delete_object(key)


@pytest.mark.parametrize(("error_code", "status"), [("NoSuchKey", 403), ("NoSuchKey", 500), ("NoSuchBucket", 404)])
def test_a23_finalizer_fails_closed_for_errors_other_than_missing_key(monkeypatch, settings, error_code, status):
    from apps.evidence.storage import StorageUnavailable

    client = Mock()
    client.get_object.side_effect = ClientError(
        {"Error": {"Code": error_code}, "ResponseMetadata": {"HTTPStatusCode": status}}, "GetObject",
    )
    monkeypatch.setattr(public_image_storage, "_client", lambda: client)
    settings.STORAGE_CAPABILITIES_FILE = ""
    key = "items/1/photo.png"
    with pytest.raises(StorageUnavailable):
        public_image_storage.finalize_upload(key)
    client.get_object.assert_called_once_with(Bucket=settings.PUBLIC_IMAGE_BUCKET, Key=key)
    client.put_object.assert_not_called()


@pytest.mark.parametrize("booking", [False, True])
def test_a25_both_public_image_finalizers_reject_pixel_bombs_before_writing(monkeypatch, image_store, booking):
    from PIL import Image
    from apps.bookings import storage as booking_storage

    storage = booking_storage if booking else public_image_storage
    key = "spaces/1/2/images/bomb.png" if booking else "items/1/bomb.png"
    payload = png()
    image_store.objects[f"staging/public-images/{key}"] = payload, "image/png"
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 3)
    assert storage.finalize_upload(key) == storage.FinalizeResult("invalid_image", len(payload))
    assert image_store.writes == []
    assert key not in image_store.objects

@pytest.mark.django_db(transaction=True)
def test_ps01_purge_receipts_survive_failure_and_redelete_late_bytes(monkeypatch, settings):
    from types import SimpleNamespace

    actor = User.objects.create_superuser(username="fxm-purge-storage")
    space = make_space("fxm-purge-storage")
    space.archived_at = timezone.now()
    space.save(update_fields=["archived_at"])
    source_id = space.pk
    key = f"evidence/{source_id}/issue/debt"
    EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", object_key=key, uploaded_by=actor)
    pending = {(settings.AWS_STORAGE_BUCKET_NAME, key), (settings.AWS_STORAGE_BUCKET_NAME, f"staging/{key}")}
    monkeypatch.setattr(purge_object_receipts.storage, "_client", lambda: StoreClient(pending))
    delete = Mock(return_value=SimpleNamespace(absence_confirmed=False))
    monkeypatch.setattr(purge_object_receipts, "delete_all_versions", delete)

    lifecycle_purge.purge(space, actor)

    assert not Makerspace.objects.filter(pk=source_id).exists()
    rows = TenantPurgeObjectReceipt.objects.filter(source_makerspace_id_snapshot=source_id)
    assert set(rows.values_list("bucket", "object_key")) == pending
    assert rows.filter(last_reconciled_at__isnull=True).count() == len(pending)
    assert delete.call_count == len(pending)
    assert _receipt_reserved("private", key)
    with pytest.raises(DatabaseError, match="receipts are permanent"):
        rows.delete()

    def remove(_client, *, bucket, key):
        pending.discard((bucket, key))
        return SimpleNamespace(absence_confirmed=True)

    delete.side_effect = remove
    due = timezone.now() + timedelta(hours=2)
    assert purge_object_receipts.reconcile_purge_objects(now=due) == 2
    assert pending == set()
    assert rows.filter(last_reconciled_at=due).count() == 2
    pending.add((settings.AWS_STORAGE_BUCKET_NAME, f"staging/{key}"))
    assert purge_object_receipts.reconcile_purge_objects(now=due + timedelta(hours=6)) == 2
    assert pending == set() and rows.count() == 2


@pytest.mark.django_db(transaction=True)
def test_ps03_purge_final_audit_failure_rolls_back_graph_and_receipts(monkeypatch):
    actor = User.objects.create_superuser(username="fxm-purge-audit")
    space = make_space("fxm-purge-audit")
    space.archived_at = timezone.now()
    space.save(update_fields=["archived_at"])
    item = make_product(space)
    photo = EvidencePhoto.objects.create(
        makerspace=space, evidence_type="issue", object_key=f"evidence/{space.pk}/issue/audit", uploaded_by=actor,
    )
    original_record = audit.record
    scheduled = Mock()
    monkeypatch.setattr(lifecycle_purge, "reconcile_purge_objects", scheduled)

    def record(writer, action, **kwargs):
        if action == "makerspace.purged":
            raise RuntimeError("purge audit rejected")
        return original_record(writer, action, **kwargs)

    monkeypatch.setattr(audit, "record", record)
    with pytest.raises(RuntimeError, match="purge audit rejected"):
        lifecycle_purge.purge(space, actor)
    assert Makerspace.objects.filter(pk=space.pk).exists()
    item.refresh_from_db()
    photo.refresh_from_db()
    assert not TenantPurgeObjectReceipt.objects.filter(source_makerspace_id_snapshot=space.pk).exists()
    assert not AuditLog.objects.filter(action__in=["makerspace.purge_started", "makerspace.purged"]).exists()
    scheduled.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize("provider", [Refund.Provider.STRIPE, Refund.Provider.RAZORPAY])
def test_f17_pending_provider_refund_blocks_portable_source_preflight(provider, monkeypatch):
    from apps.encryption.services import get_or_create_active_dek

    space = make_space("fxm-refund")
    actor = User.objects.create_superuser(username="fxm-refund-root")
    with enabled_encryption(), storage_modes(monkeypatch):
        get_or_create_active_dek(space.pk)
        payment, = Payment.objects.bulk_create([Payment(
            makerspace=space, subject_type=Payment.SubjectType.BOOKING, subject_id=99,
            provider=provider, status=Payment.Status.PAID_ONLINE, amount=Decimal("10.00"), currency="usd",
            created_by=actor,
        )])
        refund = Refund.objects.create(
            payment=payment, provider=provider, amount=Decimal("1.00"), currency="usd", created_by=actor,
        )
        with pytest.raises(SourcePreflightError) as failure:
            run_source_preflight(space)
        assert failure.value.check == "unresolved_pending_refund"
        settle_refund(refund, external_refund_id="provider-refund", status=Refund.Status.SUCCEEDED, actor=actor)
        assert run_source_preflight(space).makerspace_id == space.pk


@pytest.mark.django_db
def test_p2_8_failure_detail_is_available_to_staff_only(monkeypatch):
    staff = User.objects.create_superuser(username="fxm-readiness-staff")
    member = User.objects.create_user(username="fxm-readiness-member")
    monkeypatch.setattr(
        "apps.backup.host_readiness.assert_host_ready", Mock(side_effect=HostReadinessError("database oid 4242")),
    )
    url = reverse("readiness")
    response = authenticated_client(staff).get(url)
    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable", "code": "readiness_unavailable",
        "detail": "database oid 4242",
    }
    anonymous = authenticated_client(None)
    for client in (anonymous, authenticated_client(member)):
        response = client.get(url)
        assert response.status_code == 503
        assert response.json() == {"status": "unavailable", "code": "readiness_unavailable"}


@pytest.mark.django_db
def test_p2_5_batch_detail_and_zip_hide_revoked_qr():
    space = make_space("fxm-qr-revoked")
    staff = make_member("fxm-qr-staff", space)
    batch = QrPrintBatch.objects.create(makerspace=space, title="Labels", created_by=staff)
    for index, label in enumerate(("Revoked", "Active")):
        item = make_product(space, name=label)
        qr = QrCode.objects.create(
            makerspace=space, target_type=QrCode.TargetType.PRODUCT, target_id=item.pk,
            status=QrCode.Status.ACTIVE if index else QrCode.Status.REVOKED,
        )
        QrPrintBatchItem.objects.create(
            batch=batch, qr_code=qr, label_text=label,
            target_type=qr.target_type, target_id=qr.target_id, sort_order=index,
        )
    client = authenticated_client(staff)
    response = client.get(reverse("qr-print-batch-detail", args=[batch.pk]))
    assert response.status_code == 200
    assert response.data["items"][0]["qr_code"] is None
    assert response.data["items"][1]["qr_code"]["id"] == qr.pk
    response = client.get(reverse("qr-print-batch-download", args=[batch.pk]))
    assert response.status_code == 200
    with ZipFile(BytesIO(response.content)) as archive:
        assert archive.namelist() == ["01-active.svg"]


@pytest.mark.django_db
@pytest.mark.parametrize("selector", ["makerspace", "makerspace_id"])
def test_p2_12_aggregate_ledger_list_and_export_use_the_admitted_tenant(selector):
    home = make_space("fxm-ledger-home")
    home.frontend_domain = "ledger-home.example.test"
    home.frontend_domain_status = Makerspace.DomainStatus.VERIFIED
    home.save(update_fields=["frontend_domain", "frontend_domain_status"])
    other = make_space("fxm-ledger-other")
    client = authenticated_client(User.objects.create_superuser(username="fxm-ledger-root"))
    client.credentials()
    _request_loan(home, make_product(home, name="Home tool"), "fxm-ledger-borrower")
    _request_loan(other, make_product(other, name="Foreign tool"), "fxm-ledger-other-borrower")
    origin = {"HTTP_ORIGIN": f"https://{home.frontend_domain}"}

    response = client.get(reverse("ledger-aggregate"), {selector: home.pk}, **origin)
    assert response.status_code == 200
    assert [row["makerspace_id"] for row in response.data["results"]] == [home.pk]
    response = client.get(reverse("ledger-export-aggregate"), {selector: home.pk}, **origin)
    assert response.status_code == 200
    assert b"Home tool" in response.content and b"Foreign tool" not in response.content
    for route in ("ledger-aggregate", "ledger-export-aggregate"):
        refused = client.get(reverse(route), {selector: other.pk}, **origin)
        assert (refused.status_code, refused.json()["code"]) == (403, "permission_denied")
        missing = client.get(reverse(route), {selector: 2147483647}, **origin)
        assert (missing.status_code, missing.json()) == (refused.status_code, refused.json())
        conflict = client.get(reverse(route), {"makerspace": home.pk, "makerspace_id": other.pk})
        assert (conflict.status_code, conflict.json()["code"]) == (400, "makerspace_filter_conflict")


@pytest.mark.django_db
@pytest.mark.parametrize("capability", [False, True])
def test_mc_7_purge_reloads_current_operator(capability, monkeypatch):
    from django.core.exceptions import ValidationError
    from apps.makerspaces import capability_purge, module_purge

    space = make_space("fxm-purge-stale-authority")
    space.enabled_modules = []
    space.enabled_features = []
    space.save(update_fields=["enabled_modules", "enabled_features"])
    actor = User.objects.create_superuser(username="fxm-purge-stale-operator")
    User.objects.filter(pk=actor.pk).update(is_active=False)
    collect = Mock()
    monkeypatch.setattr(module_purge, "_collect_private_keys", collect)
    monkeypatch.setattr(capability_purge, "_collect", collect)
    with pytest.raises(ValidationError) as refusal:
        if capability:
            capability_purge.purge_capability(space, "machines.tobuy", actor)
        else:
            module_purge.purge_module(space, "membership", actor)
    assert refusal.value.code == "platform_superadmin_required"
    collect.assert_not_called()
    assert not AuditLog.objects.filter(action__in=[
        "makerspace.module_purge_started", "makerspace.capability_purge_started",
    ]).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("capability", [False, True])
def test_mc_8_closed_source_gate_refuses_before_purge_collection(capability, monkeypatch):
    from apps.makerspaces import capability_purge, module_purge
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.models_source_gate import SourceMigrationGate

    space = make_space("fxm-purge-frozen")
    space.enabled_modules = []
    space.enabled_features = []
    space.save(update_fields=["enabled_modules", "enabled_features"])
    now = timezone.now()
    SourceMigrationGate.objects.create(
        makerspace=space, state=SourceMigrationGate.State.QUIESCED, owner_id=uuid4(),
        heartbeat_at=now, lease_expires_at=now + timedelta(hours=1),
    )
    actor = User.objects.create_superuser(username="fxm-purge-frozen-operator")
    collect = Mock()
    monkeypatch.setattr(module_purge, "_collect_private_keys", collect)
    monkeypatch.setattr(capability_purge, "_collect", collect)
    with pytest.raises(SourceMigrationGateClosed) as refusal:
        if capability:
            capability_purge.purge_capability(space, "machines.tobuy", actor)
        else:
            module_purge.purge_module(space, "membership", actor)
    assert refusal.value.code == "tenant_migration_quiesced"
    collect.assert_not_called()
    assert not AuditLog.objects.filter(action__in=[
        "makerspace.module_purge_started", "makerspace.capability_purge_started",
    ]).exists()
