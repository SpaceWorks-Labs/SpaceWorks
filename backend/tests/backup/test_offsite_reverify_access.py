"""An access error says nothing about the bytes: a good offsite copy is never given up for it (B16 F5)."""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import offsite_client
from apps.backup.models import BackupArchive, BackupDestination, BackupDestinationUpload as Upload
from apps.backup.offsite_push import push_due_uploads
from apps.backup.offsite_retention import prune_offsite_copies
from apps.backup.offsite_reverify import CORRUPT_CODES, REVERIFY_AFTER, reverify_offsite_copies

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]
DIGEST = "a" * 64


@pytest.fixture
def destination(monkeypatch):
    monkeypatch.setattr(offsite_client, "destination_client", lambda _destination: object())
    return BackupDestination.objects.create(name="b16-target", bucket="b16")


def _copy(destination, *, archive=None, completed_days=60, expires_days=30):
    completed = timezone.now() - timedelta(days=completed_days)
    row_id = archive.pk if archive else uuid.uuid4()
    return Upload.objects.create(
        destination=destination, archive=archive, archive_id_snapshot=row_id, scope_snapshot="deployment",
        archive_completed_at_snapshot=completed, expected_size_bytes=10, expected_sha256=DIGEST,
        integrity_source="archive_row", remote_locator=f"b16/{row_id}", state="bytes_verified",
        uploaded_at=completed, verified_at=timezone.now() - REVERIFY_AFTER - timedelta(days=1),
        verified_size_bytes=10, verified_sha256=DIGEST, next_attempt_at=completed,
        expires_at=timezone.now() + timedelta(days=expires_days))


def _reads(monkeypatch, code=None):
    def read_back(*_args, **_kwargs):
        if code:
            raise offsite_client.OffsiteDestinationError(code)
        return 10, DIGEST
    monkeypatch.setattr(offsite_client, "read_back", read_back)


def _due(row):
    Upload.objects.filter(pk=row.pk).update(next_attempt_at=timezone.now())


@pytest.mark.parametrize("code", ["s3_403", "s3_AccessDenied", "s3_InvalidObjectState", "read_back_failed"])
def test_an_access_error_keeps_the_copy_verified_and_retries(destination, monkeypatch, code):
    row = _copy(destination)  # its primary archive is long gone
    _reads(monkeypatch, code)
    assert reverify_offsite_copies() == 0
    assert push_due_uploads() == 0
    row.refresh_from_db()
    assert row.state == "bytes_verified" and row.last_error_code == code
    assert row.next_attempt_at > timezone.now()
    assert code not in CORRUPT_CODES

    _due(row)
    _reads(monkeypatch)  # the operator fixed the key
    assert reverify_offsite_copies() == 1
    row.refresh_from_db()
    assert row.state == "bytes_verified" and row.last_error_code == ""


def test_a_corrupt_copy_without_a_primary_is_suspect_and_rechecked(destination, monkeypatch):
    row = _copy(destination)
    _reads(monkeypatch, "digest_mismatch")
    for _attempt in range(2):
        assert reverify_offsite_copies() == 0
        assert push_due_uploads() == 0
        row.refresh_from_db()
        assert row.state == "suspect" and row.last_error_code == "reverify_digest_mismatch"
        _due(row)
    assert AuditLog.objects.filter(action="backup.offsite_copy_corrupted").count() == 1  # not once per retry

    _reads(monkeypatch)
    assert reverify_offsite_copies() == 1
    row.refresh_from_db()
    assert row.state == "bytes_verified" and row.verified_sha256 == DIGEST and row.verified_size_bytes == 10


def test_a_requeued_copy_whose_primary_goes_before_the_push_is_not_abandoned(destination, monkeypatch):
    archive = BackupArchive.objects.create(
        scope="deployment", status="available", object_key="backup-archives/b16.tar.age",
        completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=1))
    row = _copy(destination, archive=archive)
    _reads(monkeypatch, "digest_mismatch")
    reverify_offsite_copies()
    row.refresh_from_db()
    assert row.state == "pending"
    BackupArchive.objects.filter(pk=archive.pk).update(status="expired")
    assert push_due_uploads() == 1
    row.refresh_from_db()
    assert row.state == "suspect" and row.holder is None


def test_a_suspect_copy_never_stands_in_for_the_newest_verified_one(destination, monkeypatch):
    deleted = []
    monkeypatch.setattr(offsite_client, "delete_remote", lambda _s3, _bucket, locator: deleted.append(locator))
    good = _copy(destination, completed_days=60, expires_days=-1)
    suspect = _copy(destination, completed_days=50, expires_days=-1)
    Upload.objects.filter(pk=suspect.pk).update(state="suspect", next_attempt_at=timezone.now())
    assert prune_offsite_copies() == 0
    _copy(destination, completed_days=1)
    assert prune_offsite_copies() == 2
    assert sorted(deleted) == sorted([good.remote_locator, suspect.remote_locator])
