"""The real offsite worker retains a retryable receipt and never certifies bytes."""
from datetime import timedelta
from hashlib import sha256

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import offsite_client, offsite_push, storage
from apps.backup.models import BackupArchive, BackupDestinationUpload
from tests.backup.offsite_test_support import make_destination
from tests.census.cases_census_D06 import sites_for
from tests.census.completion_faults_D06 import CompletionContractFailure, StorageFault
from tests.census.faults_census_D06 import FAULTS

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]
OWNERS = {"apps/backup/offsite_push.py": ("_push_one",)}


def parameters():
    for fault in FAULTS:
        marks = ()
        yield pytest.param(fault, id=fault, marks=marks)


@pytest.mark.parametrize("fault", list(parameters()))
def test_offsite_worker_preserves_source_and_retry_intent(fault, monkeypatch, settings, caplog):
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = "host", "full"
    now = timezone.now()
    archive = BackupArchive.objects.create(scope="deployment", status="available", age_encrypted=True,
        object_key="backup-archives/deployment/census.tar.age", manifest={"format": "test-format"},
        size_bytes=4, archive_sha256=sha256(b"test").hexdigest(), completed_at=now, expires_at=now + timedelta(days=1))
    destination = make_destination("remote")
    destination.set_access_key_id("access")
    destination.set_secret_access_key("secret")
    destination.save()
    assert offsite_push.enqueue_offsite_uploads() == 1
    row = BackupDestinationUpload.objects.get(archive_id_snapshot=archive.pk)
    holder = offsite_push._claim(row.pk)
    assert holder is not None
    models = (BackupArchive, AuditLog)
    before = {model._meta.label: list(model.objects.order_by("pk").values()) for model in models}
    site = next(site for site in sites_for("backup_io_completion") if site.owner == "_push_one")
    injected = StorageFault(site, fault)
    monkeypatch.setattr(storage, "client", lambda **kw: injected.sdk)
    monkeypatch.setattr(offsite_client, "client_for", lambda **kw: injected.sdk)
    assert offsite_push._push_one(row.pk, holder) is None
    injected.reached()
    row.refresh_from_db()
    expected = ("pending", "source_unavailable", 1, None, None, None, None, "")
    actual = (row.state, row.last_error_code, row.attempts, row.holder, row.claimed_until,
              row.uploaded_at, row.verified_at, row.verified_sha256)
    if actual != expected:
        raise CompletionContractFailure(f"Expected retry receipt {expected!r}, got {actual!r}")
    assert row.next_attempt_at > now
    assert {model._meta.label: list(model.objects.order_by("pk").values()) for model in models} == before
    assert (injected.sdk.put_object.call_count, injected.sdk.upload_fileobj.call_count) == (0, 0)
    assert [(r.getMessage(), r.__dict__.get("destination_id"), r.__dict__.get("error_code"))
            for r in caplog.records if r.name == offsite_push.__name__] == [
        ("backup_offsite_push_failed", destination.pk, "source_unavailable")]
