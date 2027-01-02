"""A scope's failed retained session cannot strand other scheduled scopes."""
import pytest

from apps.audit import batches, batch_scheduler
from apps.audit.anchors_base import AnchorTransportError
from apps.audit.models import AuditMacKey, AuditSigningKey
from apps.makerspaces.models import Makerspace

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.area_audit]


def test_scheduler_continues_after_each_failed_scope_discards_its_session(settings, monkeypatch, caplog):
    settings.AUDIT_ATTESTATION_ANCHOR_BACKEND = "object_storage"
    first = Makerspace.objects.create(name="First recovery scope", slug="wave-i-first")
    second = Makerspace.objects.create(name="Second recovery scope", slug="wave-i-second")
    scopes = list(AuditMacKey.objects.order_by("makerspace_id").values_list("makerspace_id", flat=True))
    assert {first.pk, second.pk} <= set(scopes)
    before = list(AuditSigningKey.objects.order_by("pk").values())
    monkeypatch.setattr(batch_scheduler, "configured_sink", object)
    attempted = []

    def unavailable(makerspace_id, sink):
        attempted.append(makerspace_id)
        raise AnchorTransportError("unavailable")

    # Keep the real session lock/discard, replacing only the external operation.
    monkeypatch.setattr(batches, "activate_scope", unavailable)
    assert batch_scheduler.run_audit_attestation() == {"sealed": 0, "failed": len(scopes)}
    assert attempted == scopes
    assert list(AuditSigningKey.objects.order_by("pk").values()) == before
    assert [record.makerspace_id for record in caplog.records
            if record.name == batch_scheduler.__name__
            and record.getMessage() == "audit_attestation_scope_failed"] == scopes
