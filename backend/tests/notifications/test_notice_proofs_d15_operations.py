"""D15 notice proof for `evidence_cleanup_failed`.

The real writer is the evidence-retention sweep: when the storage delete fails it releases the claim and the failure
policy opens one incident and queues one receipt-backed alert. Platform mail goes to the space's `manage_makerspace`
staff (an `EmailLog` on the platform connection); the in-app attention envelope also reaches staff who hold
`upload_evidence` (the cleanup owner). Nobody in another space, and nobody without either action, is told.
"""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.evidence import storage
from apps.evidence.models import EvidenceObjectRetentionState, EvidenceUploadFinalization
from apps.evidence.services_retention import sweep_evidence_retention
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_email import EmailLog
from apps.makerspaces.models import Makerspace
from tests.account_split.p1_helpers import staff
from tests.evidence.test_object_retention import make_manager, make_photo, make_space

pytestmark = [pytest.mark.django_db, pytest.mark.area_notifications, pytest.mark.area_evidence_uploads]


def test_evidence_cleanup_failed_alerts_exactly_the_evidence_authorities_once_and_a_cooldown_replay_adds_none(
        settings, monkeypatch):
    key = "evidence_cleanup_failed"
    settings.EVIDENCE_OBJECT_EXPIRY_ENABLED = True
    settings.EVIDENCE_OBJECT_RETENTION_DAYS = 30
    settings.STORAGE_PRESIGN_METHOD = "put"
    space = make_space("d15-cleanup")
    manager = make_manager("d15-cleanup-manager", space)
    inventory, _m = staff(space, "d15-cleanup-inventory", role="inventory_manager", email="inv@example.test")
    machines, _m2 = staff(space, "d15-cleanup-machines", role="machine_manager", email="mac@example.test")
    foreign_space = make_space("d15-cleanup-foreign")
    foreign = make_manager("d15-cleanup-foreign-manager", foreign_space)
    photo = make_photo(space, manager, size=75)
    EvidenceUploadFinalization.objects.create(
        evidence=photo, status=EvidenceUploadFinalization.Status.FINALIZED, size_bytes=75, quota_charged=True)
    Makerspace.objects.filter(pk=space.pk).update(storage_bytes_used=75)
    monkeypatch.setattr("apps.makerspaces.limits.is_self_host", lambda: False)
    monkeypatch.setattr(storage, "object_size", lambda _key: 75)
    monkeypatch.setattr(storage, "delete_object_strict",
                        lambda _key, **_kwargs: (_ for _ in ()).throw(storage.StorageUnavailable()))
    mails = EmailLog.objects.filter(source_kind="operations.attention", event=key)
    envelopes = NotificationEnvelope.objects.filter(source_kind="operations.attention", event=key)
    assert not mails.exists() and not envelopes.exists()
    summary = sweep_evidence_retention(now=timezone.now() + timedelta(days=31))
    assert summary["photos_failed"] == 1
    assert EvidenceObjectRetentionState.objects.get(evidence=photo).status == "expiring"
    assert AuditLog.objects.filter(action="operations.failure_alerted", makerspace=space).count() == 1
    assert mails.count() == 1  # platform mail only to the manage_makerspace holder
    assert set(mails.values_list("recipient_id", flat=True)) == {manager.pk}
    assert set(mails.values_list("connection_kind", flat=True)) == {"platform"}
    assert envelopes.count() == 2  # the in-app attention notice also reaches the upload_evidence holder
    assert set(envelopes.values_list("recipient_id", flat=True)) == {manager.pk, inventory.pk}
    assert set(envelopes.values_list("makerspace_id", flat=True)) == {space.pk}
    assert set(envelopes.values_list("audience", flat=True)) == {"member"}
    assert not envelopes.filter(recipient__in=[machines, foreign]).exists()
    assert not mails.filter(recipient__in=[machines, foreign, inventory]).exists()
    sweep_evidence_retention(now=timezone.now() + timedelta(days=32))  # still failing: inside the six-hour cooldown
    assert AuditLog.objects.filter(action="operations.failure_alerted", makerspace=space).count() == 1
    assert mails.count() == 1 and envelopes.count() == 2
