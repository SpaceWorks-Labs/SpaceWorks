"""A cancelled upload leaves a record without a file; a move takes the record and no file (F49)."""
from types import SimpleNamespace

import pytest

from apps.backup import storage
from apps.evidence.models import EvidencePhoto
from apps.tenant_migration import object_export
from apps.tenant_migration.object_import import _manifest_records
from apps.tenant_migration.tenant_dump_lineage import object_ledger
from tests.backup.space_restore_helpers import make_user, seed_space
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def _download(_bucket, key, destination, **_kwargs):
    if key.startswith("move/"):
        raise storage.BackupObjectMissing("gone")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b"x")
    return {"size": 1, "sha256": "a" * 64, "version_id": None, "content_type": ""}


def test_only_an_unfinished_upload_travels_without_its_file(monkeypatch, tmp_path):
    with enabled_encryption():
        member = make_user("move-member")
        space, _request = seed_space("move-unfinished", member)
        photo = EvidencePhoto.objects.create(
            makerspace=space, evidence_type="issue", object_key="move/never.jpg", uploaded_by=member,
            consumption_state="unconsumed")
        monkeypatch.setattr(storage, "download_object", _download)
        monkeypatch.setattr(storage, "require_bucket", lambda _kind: None)
        modes = {"private": "guarded", "public_image": "guarded"}

        records = object_export.capture_tenant_objects(tmp_path / "one", space, modes)
        (record,) = [item for item in records if item["source_key"] == photo.object_key]
        assert (record["retention_state"], record["size"]) == ("never_uploaded", 0)
        assert record in _manifest_records(tmp_path / "one")  # the import accepts the shape
        (entry,) = [item for item in object_ledger(records) if item["key"] == photo.object_key]
        assert entry["retention_state"] == "never_uploaded"

        EvidencePhoto.objects.create(
            makerspace=space, evidence_type="issue", object_key="move/lost.jpg", uploaded_by=member,
            consumption_state="consumed")
        with pytest.raises(object_export.SourceMigrationObjectError) as refused:
            object_export.capture_tenant_objects(tmp_path / "two", space, modes)
        assert refused.value.source_key == "move/lost.jpg"
