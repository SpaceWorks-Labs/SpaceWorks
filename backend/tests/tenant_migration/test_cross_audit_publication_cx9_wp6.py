"""R04: real publication refuses changed money before exposing sealed bytes."""
from unittest.mock import Mock

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.payments.models import ManualSettlement, Payment
from apps.tenant_migration import tenant_dump_publication as publication
from apps.tenant_migration.models import TenantDumpCapture
from apps.tenant_migration.money_digest import money_fingerprint
from apps.tenant_migration.tenant_dump_errors import TenantDumpBuildError, TenantDumpPublicationRefused
from tests.tenant_migration.tenant_dump_d3_helpers import makerspace, manager
from tests.tenant_migration.test_money_drift_d5 import _pending
from tests.tenant_migration.test_tenant_dump_publication_d3 import _pending_capture

# The retained-session guard discards its physical connection on refusal. Real
# commits keep the refusal and on_commit cleanup durable across that reconnect.
pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_tenant_migration]


@pytest.mark.parametrize("change", ["settle", "new_debt", "checkout", "native_intent"])
@pytest.mark.parametrize("deleted", [False, True], ids=["cleanup-retry", "cleanup-confirmed"])
def test_money_drift_records_one_refusal_without_publication_or_debt_rewrite(
        change, deleted, settings, monkeypatch):
    settings.AUDIT_ATTESTATION_ANCHOR_BACKEND = "object_storage"
    settings.AUDIT_ATTESTATION_S3_BUCKET = "wp6-audit-anchors"
    settings.AUDIT_ATTESTATION_RETENTION_DAYS = 1
    settings.AUDIT_ATTESTATION_DEPLOYMENT_ID = "wp6-deployment"
    monkeypatch.setattr("apps.tenant_migration.tenant_dump_audit_anchors."
        "ObjectStorageAnchorSink.fetch_scope_head", lambda *_: (-1, None, None))
    space = makerspace("wp6-publication")
    actor = manager(space)
    payment = _pending(space, actor, 1)
    capture = _pending_capture(space, actor)
    capture.money_fingerprint_sha256 = money_fingerprint(space.pk)
    capture.artifact_sha256, capture.artifact_size_bytes = "a" * 64, 123
    capture.save()
    original_key = capture.unpublished_object_key
    if change == "settle":
        Payment.objects.filter(pk=payment.pk).update(status=Payment.Status.PAID_OFFLINE)
        ManualSettlement.objects.create(payment=payment, method="cash", amount=payment.amount,
            currency=payment.currency, received_at=timezone.now(), recorded_by=actor)
    elif change == "new_debt":
        _pending(space, actor, 2)
    elif change == "checkout":
        Payment.objects.filter(pk=payment.pk).update(provider="stripe", online_rail="checkout",
            stripe_checkout_session_id="cs_wp6", stripe_checkout_url="https://checkout.test/wp6")
    else:
        Payment.objects.filter(pk=payment.pk).update(provider="stripe",
            online_rail=Payment.OnlineRail.NATIVE_PAYMENT_INTENT, stripe_payment_intent_id="pi_wp6")
    money = list(Payment.objects.filter(makerspace=space).order_by("pk").values())
    receipts = list(ManualSettlement.objects.filter(payment__makerspace=space).values())
    before = AuditLog.objects.count()
    # Isolate the unrelated artifact-lineage proof, never the money fence under test.
    monkeypatch.setattr(publication, "_verify_publication_lineage", Mock())
    delete = Mock(return_value=deleted)
    staging = Mock()
    upload = Mock()
    monkeypatch.setattr(publication.storage, "delete_archive", delete)
    monkeypatch.setattr(publication.storage, "upload_archive", upload)
    monkeypatch.setattr(publication, "_delete_capture_staging", staging)
    with pytest.raises(TenantDumpPublicationRefused, match="Source money state changed after capture"):
        publication.publish_tenant_dump(capture.pk)
    capture.refresh_from_db()
    assert (capture.status, capture.refusal_code) == (TenantDumpCapture.Status.REFUSED, "money_drift")
    assert (capture.object_key, capture.download_token_digest, capture.download_token_expires_at,
            capture.download_token_consumed_at, capture.published_at) == (None, "", None, None, None)
    assert (capture.artifact_sha256, capture.artifact_size_bytes) == ("a" * 64, 123)
    assert capture.unpublished_object_key == ("" if deleted else original_key)
    delete.assert_called_once_with(original_key)
    staging.assert_called_once_with(capture.pk)
    upload.assert_not_called()
    assert list(Payment.objects.filter(makerspace=space).order_by("pk").values()) == money
    assert list(ManualSettlement.objects.filter(payment__makerspace=space).values()) == receipts
    assert AuditLog.objects.count() == before + 1
    entry = AuditLog.objects.get(action="tenant_migration.tenant_dump_publication_refused",
        makerspace=space, target_id=str(capture.pk))
    assert (entry.actor_id, entry.meta) == (actor.pk, {
        "reason_code": "money_drift", "detail": capture.refusal_detail})
    assert AuditLog.objects.filter(action="tenant_migration.tenant_dump_published", makerspace=space).count() == 0
    retained = TenantDumpCapture.objects.filter(pk=capture.pk).values().get()
    with pytest.raises(TenantDumpBuildError, match="not pending publication"):
        publication.publish_tenant_dump(capture.pk)
    assert TenantDumpCapture.objects.filter(pk=capture.pk).values().get() == retained
    assert AuditLog.objects.count() == before + 1
    assert delete.call_count == 1
    # A failed deletion is durable debt, cleared only after confirmed deletion.
    from apps.tenant_migration.tenant_dump_cleanup import cleanup_refused_tenant_dump_artifacts
    delete.reset_mock()
    delete.return_value = True
    assert cleanup_refused_tenant_dump_artifacts() == (0 if deleted else 1)
    capture.refresh_from_db()
    assert (capture.status, capture.refusal_code, capture.unpublished_object_key) == (
        TenantDumpCapture.Status.REFUSED, "money_drift", "")
    assert cleanup_refused_tenant_dump_artifacts() == 0
    if deleted:
        delete.assert_not_called()
    else:
        delete.assert_called_once_with(original_key)
    assert list(Payment.objects.filter(makerspace=space).order_by("pk").values()) == money
    assert list(ManualSettlement.objects.filter(payment__makerspace=space).values()) == receipts
    assert AuditLog.objects.count() == before + 1


@pytest.mark.parametrize("rail_enabled", [False, True])
@pytest.mark.parametrize("debts", [0, 2], ids=["no-debt", "two-currencies"])
def test_unchanged_money_publishes_once_with_or_without_the_optional_rail(
        rail_enabled, debts, settings, monkeypatch):
    import hashlib
    import hmac
    from datetime import timedelta

    settings.AUDIT_ATTESTATION_ANCHOR_BACKEND = "object_storage"
    settings.AUDIT_ATTESTATION_S3_BUCKET = "wp6-audit-anchors"
    settings.AUDIT_ATTESTATION_RETENTION_DAYS = 1
    settings.AUDIT_ATTESTATION_DEPLOYMENT_ID = "wp6-deployment"
    monkeypatch.setattr("apps.tenant_migration.tenant_dump_audit_anchors."
        "ObjectStorageAnchorSink.fetch_scope_head", lambda *_: (-1, None, None))
    space = makerspace("wp6-publication-money-preserved")
    actor = manager(space)
    for index, currency in enumerate(["usd", "inr"][:debts], start=1):
        payment = _pending(space, actor, index)
        Payment.objects.filter(pk=payment.pk).update(currency=currency)
    capture = _pending_capture(space, actor)
    capture.money_fingerprint_sha256 = money_fingerprint(space.pk)
    capture.artifact_sha256, capture.artifact_size_bytes = "a" * 64, 123
    capture.save()
    key = capture.unpublished_object_key
    modules = set(space.enabled_modules) - {"payments"}
    space.enabled_modules = sorted(modules | ({"payments"} if rail_enabled else set()))
    space.save(update_fields=["enabled_modules"])
    money = list(Payment.objects.filter(makerspace=space).order_by("pk").values())
    assert money_fingerprint(space.pk) == capture.money_fingerprint_sha256
    now = timezone.now()
    monkeypatch.setattr(timezone, "now", lambda: now)
    monkeypatch.setattr(publication, "_verify_publication_lineage", Mock())
    staging, delete = Mock(), Mock()
    monkeypatch.setattr(publication, "_delete_capture_staging", staging)
    monkeypatch.setattr(publication.storage, "delete_archive", delete)
    before = AuditLog.objects.count()
    published, token = publication.publish_tenant_dump(capture.pk)
    assert (published.status, published.object_key, published.unpublished_object_key) == (
        TenantDumpCapture.Status.PUBLISHED, key, "")
    assert len(token) == 43
    assert published.download_token_digest == hmac.new(
        settings.SECRET_KEY.encode(), token.encode(), hashlib.sha256).hexdigest()
    assert published.download_token_expires_at == now + timedelta(seconds=settings.BACKUP_DOWNLOAD_TTL_SECONDS)
    assert (published.published_at, published.download_token_consumed_at) == (now, None)
    assert list(Payment.objects.filter(makerspace=space).order_by("pk").values()) == money
    assert AuditLog.objects.count() == before + 1
    entry = AuditLog.objects.get(makerspace=space, action="tenant_migration.tenant_dump_published")
    assert (entry.actor_id, entry.target_id, entry.meta) == (actor.pk, str(capture.pk), {
        "artifact_sha256": "a" * 64, "artifact_size_bytes": 123,
        "recipient_fingerprints": [item["fingerprint"] for item in capture.tenant_recipients]})
    retained = TenantDumpCapture.objects.filter(pk=capture.pk).values().get()
    with pytest.raises(TenantDumpBuildError, match="not pending publication"):
        publication.publish_tenant_dump(capture.pk)
    assert TenantDumpCapture.objects.filter(pk=capture.pk).values().get() == retained
    assert AuditLog.objects.count() == before + 1
    staging.assert_called_once_with(capture.pk)
    delete.assert_not_called()
