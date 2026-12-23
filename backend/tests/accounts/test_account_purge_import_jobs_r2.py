"""line-operations-02-r2 F3 (decision 2066): an erased account's import uploads and parsed rows go at purge."""
from datetime import timedelta
from unittest.mock import patch

import pytest
from cryptography.fernet import Fernet
from django.core.files.base import ContentFile
from django.utils import timezone

from apps.accounts import account_purge as purge
from apps.admin_api.models import BulkImportJob
from apps.audit.models import AuditLog
from apps.makerspaces.secrets import encrypt_value
from tests.accounts import deletion_factories as f

pytestmark = pytest.mark.django_db


@pytest.fixture
def archived(settings):
    settings.API_CLIENT_ENC_KEY = Fernet.generate_key().decode()
    user = f.identity()
    user.email = "import-erasure@example.test"
    user.is_active = False
    user.deletion_requested_at = timezone.now() - timedelta(days=91)
    user.deletion_purge_after = timezone.now() - timedelta(days=1)
    user.deletion_email_ciphertext = encrypt_value(user.email)
    user.save()
    return user


def _job(user, tenant, status, name):
    job = BulkImportJob.objects.create(
        makerspace=tenant, actor=user, mode="preview", status=status, rows=[{"name": "Drill"}],
        mapping={"name": "Name"}, result={"valid": True}, total_rows=1, created_count=1,
        completed_at=timezone.now() if status == "completed" else None)
    job.upload.save(name, ContentFile(b"name\nDrill\n"))
    return job


def _run(user):
    counts = {"purged": 0, "skipped": 0, "failed": 0}
    purge.purge_account(user.pk, counts)
    return counts


def test_purge_erases_pending_and_completed_import_jobs_and_their_objects(archived):
    tenant = f.space()
    other = f.identity()
    pending, completed = _job(archived, tenant, "pending", "r2-pending.csv"), _job(archived, tenant, "completed", "r2-done.csv")
    kept = _job(other, tenant, "completed", "r2-other.csv")
    names = [pending.upload.name, completed.upload.name]
    storage = pending.upload.storage
    _run(archived)
    for job in (pending, completed):
        job.refresh_from_db()
        assert job.rows == [] and not job.upload
        assert (job.total_rows, job.created_count, job.result, job.mapping) == (1, 1, {"valid": True}, {"name": "Name"})
    assert (pending.status, completed.status) == ("pending", "completed")
    assert not any(storage.exists(name) for name in names)
    kept.refresh_from_db()
    assert kept.rows == [{"name": "Drill"}] and storage.exists(kept.upload.name)
    entry = AuditLog.objects.get(makerspace=tenant, action="bulk_import.payload_erased")
    assert entry.meta == {"count": 2}


def test_storage_failure_keeps_the_reference_for_a_retry(archived):
    tenant = f.space()
    job = _job(archived, tenant, "completed", "r2-retry.csv")
    with patch("apps.admin_api.tasks._delete_import_upload", side_effect=RuntimeError("storage down")):
        counts = _run(archived)
    job.refresh_from_db()
    assert counts["failed"] >= 1
    assert job.upload and job.rows == [{"name": "Drill"}]
    assert job.upload.storage.exists(job.upload.name)
    archived.refresh_from_db()
    assert archived.account_purged_at is None
    _run(archived)
    job.refresh_from_db()
    assert not job.upload and job.rows == []
