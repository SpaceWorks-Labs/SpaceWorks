"""One backup with a cancelled upload, a lost file and an unprocessed one, read by every consumer (F65, F66)."""
import hashlib
import json
from types import SimpleNamespace

import pytest

from apps.backup import lost_files, storage
from apps.backup.restore_drill_checks import _verify_objects
from apps.backup.space_extract import ABSENT_LISTS, _copy_objects
from apps.backup.space_restore_objects import validate_archive_objects
from apps.backup.space_restore_plan import SpaceArchive
from apps.evidence.models import EvidencePhoto
from apps.tenant_migration import object_export
from apps.tenant_migration.import_report_lines import report_lines
from apps.tenant_migration.object_import import _manifest_records, records_without_a_file
from apps.tenant_migration.tenant_dump_lineage import object_ledger
from apps.tenant_migration.tenant_dump_objects import package_staged_objects
from tests.backup.space_restore_helpers import make_user, seed_space
from tests.encryption.conftest import enabled_encryption

pytestmark = pytest.mark.django_db(transaction=True)


def test_only_states_before_arrival_count_as_never_uploaded():
    for label, condition in lost_files.UNFINISHED.items():
        states = str(condition)
        assert "uploaded'" not in states and "validating" not in states and "failed" not in states, label


def _photo(space, member, key, state):
    EvidencePhoto.objects.create(makerspace=space, evidence_type="issue", object_key=key, uploaded_by=member,
                                 consumption_state=state)


def test_one_backup_through_every_reader(monkeypatch, tmp_path):
    from apps.accounts.models import MemberSavedAsset

    with enabled_encryption():
        member = make_user("reader-member")
        space, _request = seed_space("every-reader", member)
        _photo(space, member, "read/cancelled.jpg", "unconsumed")
        _photo(space, member, "read/lost.jpg", "consumed")
        MemberSavedAsset.objects.create(user=member, object_key="read/unprocessed.pdf", state="validating",
                                        staging_key="read/staging", verification_key="read/verify", size_bytes=1)
        monkeypatch.setattr(storage, "require_bucket", lambda _kind: None)

        absent = [{"bucket_kind": "private", "key": key, "reason": "not in the store"}
                  for key in ("read/cancelled.jpg", "read/lost.jpg")]
        facts = lost_files.account(
            SimpleNamespace(scope="makerspace", makerspace_id=space.pk, pk=None), [], absent)
        manifest = {"storage": {"objects": [], **facts}}
        assert lost_files.files_missing(manifest) == 1  # offsite, retention, notice and drill count this
        assert [item["key"] for item in facts["never_uploaded"]] == ["read/cancelled.jpg"]

        # Extracting a space from a whole-server backup accepts both kinds and keeps their names (F65).
        wanted = {"private": {"read/cancelled.jpg": {}, "read/lost.jpg": {}}, "public_image": {}}
        (tmp_path / "objects").mkdir()
        assert _copy_objects(tmp_path, manifest, wanted, tmp_path / "out") == []
        assert {name for name in ABSENT_LISTS if name in manifest["storage"]} == {"not_captured", "never_uploaded"}
        (tmp_path / "manifest.json").write_text(
            json.dumps({"scope": "makerspace", "makerspace_id": space.pk, **manifest}), encoding="utf-8")
        archive = SpaceArchive(tmp_path)
        assert [item["key"] for item in archive.not_captured()] == ["read/lost.jpg"]  # only this needs the tick
        validate_archive_objects(archive)
        assert _verify_objects(archive) == 0

        # A move: the cancelled upload travels alone, a lost file stops it, and so does an unprocessed one.
        assert lost_files.expects_no_file("private", "read/cancelled.jpg")
        assert not lost_files.expects_no_file("private", "read/lost.jpg")
        assert not lost_files.expects_no_file("private", "read/unprocessed.pdf")

        def download(_bucket, key, destination, **_kwargs):
            if key == "read/cancelled.jpg":
                raise storage.BackupObjectMissing("gone")
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"x")
            return {"size": 1, "sha256": hashlib.sha256(b"x").hexdigest(), "version_id": None, "content_type": ""}

        monkeypatch.setattr(storage, "download_object", download)
        move = tmp_path / "move"
        records = object_export.capture_tenant_objects(
            move, space, {"private": "guarded", "public_image": "guarded"})
        assert records_without_a_file(move) == [{"bucket_kind": "private", "key": "read/cancelled.jpg"}]
        assert len(_manifest_records(move)) == len(records)
        lines = list(report_lines({"files_without_records": records_without_a_file(move)}))
        assert "read/cancelled.jpg" in lines[0]
        staged = [{**record, "member_path": str(object_export.object_member_path(
            record["bucket_kind"], record["source_key"]).as_posix())} for record in records]
        assert {item["key"] for item in object_ledger(records)} >= {"read/cancelled.jpg", "read/lost.jpg"}
        packaged = package_staged_objects(move, tmp_path / "bundle", staged)
        assert [item for item in packaged if item.get("retention_state") == "never_uploaded"]
