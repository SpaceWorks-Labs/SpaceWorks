import json
from datetime import timedelta
from types import SimpleNamespace
import uuid

import pytest
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.backup.models import BackupArchive, RestoreOperation
from apps.backup.outer_manifest import manifest_digest
from apps.backup.restore_control_records import rehydrate_control_record
from apps.backup.restore_services import request_restore


pytestmark = pytest.mark.django_db


def _mid_build_archive():
    archive_id = uuid.uuid4()
    return BackupArchive.objects.create(
        id=archive_id,
        scope=BackupArchive.Scope.DEPLOYMENT,
        status=BackupArchive.Status.RUNNING,
        object_key=f"backup-archives/deployment/{archive_id}.tar.age",
        build_holder=uuid.uuid4(),
    )


def test_available_archive_requires_expiry():
    with pytest.raises(IntegrityError), transaction.atomic():
        BackupArchive.objects.create(
            scope=BackupArchive.Scope.DEPLOYMENT,
            status=BackupArchive.Status.AVAILABLE,
            object_key=f"backup-archives/deployment/{uuid.uuid4()}.tar.age",
            expires_at=None,
        )


def rehydrate_fixture(archive, kind, tmp_path, *, completed=None, expires=None):
    restore_id = uuid.uuid4()
    completed = completed or timezone.now()
    expires = expires or completed + timedelta(days=7)
    control = tmp_path / "control.json"
    manifest = tmp_path / "manifest.json"
    payload = {"archive_id": str(archive.pk)}
    control.write_text(json.dumps({
        "restore_id": str(restore_id), "kind": kind,
        "decision": "reset" if kind == RestoreOperation.Kind.DISASTER else "proceed",
        "archive": {
            "id": str(archive.pk), "object_key": archive.object_key, "sha256": "a" * 64,
            "size_bytes": 47, "completed_at": completed.isoformat(), "expires_at": expires.isoformat(),
            "manifest_sha256": manifest_digest(payload),
        },
    }), encoding="utf-8")
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    return rehydrate_control_record(
        restore_id,
        {
            "archive_id": str(archive.pk),
            "kind": kind,
            "control_record": str(control),
            "manifest": str(manifest),
        },
    )


def test_rehydration_finalizes_mid_build_archive_with_original_retention_expiry(tmp_path):
    archive = _mid_build_archive()
    completed = timezone.now() - timedelta(days=2)
    expires = completed + timedelta(days=7)
    rehydrate_fixture(archive, RestoreOperation.Kind.DISASTER, tmp_path, completed=completed, expires=expires)
    archive.refresh_from_db()
    assert archive.status == BackupArchive.Status.AVAILABLE
    assert (archive.completed_at, archive.expires_at) == (completed, expires)


def test_archive_expiry_cannot_be_replaced_after_finalization():
    archive = _mid_build_archive()
    expires_at = timezone.now() + timedelta(days=1)
    BackupArchive.objects.filter(pk=archive.pk).update(
        status=BackupArchive.Status.AVAILABLE,
        expires_at=expires_at,
    )

    with pytest.raises(DatabaseError, match="immutable backup archive expiry"), transaction.atomic():
        BackupArchive.objects.filter(pk=archive.pk).update(
            expires_at=expires_at + timedelta(days=1)
        )


def test_restore_boundary_rejects_available_archive_without_expiry():
    archive = SimpleNamespace(
        scope=BackupArchive.Scope.DEPLOYMENT,
        status=BackupArchive.Status.AVAILABLE,
        expires_at=None,
        manifest={"format": "spaceworks-phase5a-v2"},
    )
    with pytest.raises(ValidationError, match="not available"):
        request_restore(SimpleNamespace(username="operator"), archive, RestoreOperation.Kind.DISASTER)
