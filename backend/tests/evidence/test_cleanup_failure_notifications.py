"""Durable cleanup failure keeps immutable evidence and emits redacted authorized work."""
import pytest
from datetime import timedelta

from apps.evidence.retention_policy import effective_retention_days
from apps.audit.models import AuditLog
from apps.evidence.services_retention import _claim, _release
from apps.evidence.models import EvidencePhoto, EvidenceObjectRetentionState
from apps.integrations.models_contract import NotificationEnvelope
from apps.integrations.models_email import EmailLog
from tests.evidence.test_abandoned_upload_cleanup import space, photo

pytestmark = [pytest.mark.django_db, pytest.mark.area_evidence_uploads]


def test_failed_retention_release_keeps_evidence_and_cooldown_deduplicates():
    tenant = space("cleanup-failure")
    original = photo(tenant)
    before = {field.name: getattr(original, field.attname) for field in original._meta.concrete_fields}
    expiry = original.created_at + timedelta(days=effective_retention_days(tenant.pk), seconds=1)
    claim = _claim(original.pk, now=expiry)
    assert claim is not None
    _release(claim, RuntimeError("private-storage-key"))
    _release(claim, RuntimeError("duplicate"))
    state = EvidenceObjectRetentionState.objects.get(evidence=original)
    assert state.claim_token is None
    assert state.status == "expiring"
    original.refresh_from_db()
    assert {field.name: getattr(original, field.attname) for field in original._meta.concrete_fields} == before
    assert EvidencePhoto.objects.filter(pk=original.pk).count() == 1
    assert AuditLog.objects.filter(action="operations.failure_alerted").count() == 1
    assert list(EmailLog.objects.filter(source_kind="operations.attention").values_list("recipient_id", "event")) == [(original.uploaded_by_id, "evidence_cleanup_failed")]
    assert list(NotificationEnvelope.objects.filter(source_kind="operations.attention").values_list("recipient_id", flat=True)) == [original.uploaded_by_id]
    assert "private-storage-key" not in repr(AuditLog.objects.get(action="operations.failure_alerted").meta)
