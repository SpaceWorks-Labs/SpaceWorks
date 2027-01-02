"""FIX-895: a losing concurrent archive import must never delete the object the winner's row references."""
import hashlib
import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import User
from apps.backup import storage
from apps.backup.archive_import import import_disaster_archive
from apps.backup.models import BackupArchive


@pytest.mark.django_db
def test_loser_deletes_only_its_own_object_not_the_winners(monkeypatch, tmp_path):
    actor = User.objects.create_superuser(username="fix895-import", password="secret")
    payload = b"encrypted archive"
    encrypted = tmp_path / "archive.tar.age"
    encrypted.write_bytes(payload)
    archive_id = uuid.uuid4()
    manifest = {"format": "spaceworks-phase5a-v2", "archive_id": str(archive_id),
                "scope": BackupArchive.Scope.DEPLOYMENT, "age_encrypted": True}
    winner_key = f"backup-archives/deployment/{archive_id}.winner.tar.age"
    uploaded, deleted = [], []

    def upload(key, path):
        uploaded.append(key)
        # The winner commits its row while this (losing) attempt is still uploading.
        BackupArchive.objects.create(
            id=archive_id, scope=BackupArchive.Scope.DEPLOYMENT, requested_by=actor,
            status=BackupArchive.Status.AVAILABLE, object_key=winner_key, age_encrypted=True,
            expires_at=timezone.now() + timedelta(days=1))

    monkeypatch.setattr(storage, "upload_archive", upload)
    monkeypatch.setattr(storage, "delete_archive", deleted.append)
    with pytest.raises(Exception):
        import_disaster_archive(actor, encrypted, manifest, expected_sha256=hashlib.sha256(payload).hexdigest())

    assert len(uploaded) == 1 and uploaded[0] != winner_key
    assert deleted == uploaded  # only what this attempt wrote
    assert winner_key not in deleted
    assert BackupArchive.objects.get(pk=archive_id).object_key == winner_key
