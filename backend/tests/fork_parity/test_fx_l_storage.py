"""Regression coverage for retained versions, capture proofs and rollback cleanup."""

from datetime import timedelta
import hashlib
from io import BytesIO, StringIO
from pathlib import Path
import os
import subprocess
import tarfile
from types import SimpleNamespace
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.backup import compound_archive, object_restore, storage, storage_promotion
from apps.backup.build_errors import BackupBuildError
from apps.backup.models import BackupArchive, DeploymentRecoveryState, RestoreOperation, RestoreRollbackObject
from apps.backup.producer_capability import installed_migration_version
from apps.data_export import storage as export_storage, tasks
from apps.data_export.models import DataExportJob
from apps.makerspaces import limits
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor, make_space

ROOT = Path(__file__).resolve().parents[3]


def _s3_error(code):
    return ClientError({"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": 404}}, "read")


def test_capture_pins_the_newest_exact_version_across_all_pages(monkeypatch, tmp_path):
    at = timezone.now()
    calls = []

    def versions(*args, **kwargs):
        yield {"Versions": [{"Key": "file", "VersionId": "old", "LastModified": at - timedelta(days=1)}]}
        yield {"Versions": [
            {"Key": "file.old", "VersionId": "neighbor", "LastModified": at + timedelta(days=1)},
            {"Key": "file", "VersionId": "new", "LastModified": at},
        ]}

    def read(**parameters):
        calls.append(parameters)
        return {"Body": BytesIO(b"image")}

    def absent(**kwargs):
        raise _s3_error("404")

    monkeypatch.setattr(storage, "client", lambda: SimpleNamespace(head_object=absent, get_object=read))
    monkeypatch.setattr(storage, "version_pages", versions)
    item = storage.download_object("private", "file", tmp_path / "image", versioned=True)
    assert item["version_id"] == "new"
    assert calls == [{"Bucket": "private", "Key": "file", "VersionId": "new"}]


def test_missing_bucket_is_not_treated_as_a_missing_object(monkeypatch, tmp_path):
    def absent(**kwargs):
        raise _s3_error("NoSuchBucket")

    monkeypatch.setattr(storage, "client", lambda: SimpleNamespace(head_object=absent))
    monkeypatch.setattr(storage, "version_pages", lambda *a, **kw: pytest.fail("missing bucket was listed"))
    with pytest.raises(storage.BackupStorageError, match="Could not capture storage object"):
        storage.download_object("private", "file", tmp_path / "image", versioned=True)


def test_a_missing_pinned_storage_version_refuses_a_staging_fallback(monkeypatch, tmp_path):
    reads = []

    def read(**parameters):
        reads.append(parameters)
        raise _s3_error("NoSuchVersion")

    monkeypatch.setattr(storage, "client", lambda: SimpleNamespace(
        head_object=lambda **kwargs: {"VersionId": "pinned"}, get_object=read,
    ))
    with pytest.raises(storage.BackupStorageError, match="Could not capture storage object"):
        storage.download_object("private", "file", tmp_path / "image", versioned=True)
    assert reads == [{"Bucket": "private", "Key": "file", "VersionId": "pinned"}]


@pytest.mark.parametrize("when", ["before", "during"])
def test_compound_projection_refuses_a_changed_frozen_source_dump(monkeypatch, tmp_path, when):
    original = b"frozen source dump"
    path = tmp_path / "database.dump"
    path.write_bytes(original)
    capture = compound_archive.CompoundCapture(
        archive=SimpleNamespace(), root=tmp_path, modes={}, platform_recipients=[],
    )
    capture.source_dump_sha256 = hashlib.sha256(original).hexdigest()
    capture.expected_main_ledger = {}
    capture.object_plan = SimpleNamespace(verify_component=lambda *_: None)
    if when == "before":
        path.write_bytes(b"changed")

    def project(source, output, *_):
        if when == "before":
            pytest.fail("changed source reached the projector")
        source.write_bytes(b"changed during projection")
        output.write_bytes(b"projected output")

    monkeypatch.setattr(compound_archive, "project_readable_main_dump", project)
    with pytest.raises(BackupBuildError, match="frozen source dump changed"):
        capture.project_readable_main({"storage": {"objects": []}})
    assert not (tmp_path / ".main-build").exists()


def test_migration_fingerprint_includes_helpers_and_refuses_symlinks(tmp_path):
    package = tmp_path / "accounts" / "migrations"
    package.mkdir(parents=True)
    (package / "0001_initial.py").write_bytes(b"initial")
    helper = package / "_migration_helpers.py"
    helper.write_bytes(b"before")
    target = tmp_path / "replacement"
    target.write_bytes(b"elsewhere")
    before = installed_migration_version(tmp_path)
    helper.write_bytes(b"after")
    assert installed_migration_version(tmp_path) != before
    helper.unlink()
    helper.symlink_to(target)
    with pytest.raises(OSError, match="not a regular file"):
        installed_migration_version(tmp_path)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="requires a POSIX FIFO")
def test_migration_fingerprint_refuses_a_special_file_without_reading_it(tmp_path):
    package = tmp_path / "accounts" / "migrations"
    package.mkdir(parents=True)
    (package / "0001_initial.py").write_bytes(b"initial")
    os.mkfifo(package / "_helper.py")
    with pytest.raises(OSError, match="not a regular file"):
        installed_migration_version(tmp_path)


@pytest.mark.parametrize("child_first", [False, True])
def test_decrypted_tar_screen_refuses_file_directory_conflict_before_extraction(tmp_path, child_first):
    from apps.backup.import_preflight import ImportPreflightError
    from apps.backup.import_preflight_bundle import read_bundle_manifest

    path = tmp_path / "archive.tar"
    paths = ["objects/private/file", "objects/private/file/child"]
    if child_first:
        paths.reverse()
    with tarfile.open(path, "w") as archive:
        for name in paths:
            archive.addfile(tarfile.TarInfo(name))
    with pytest.raises(ImportPreflightError, match=r"\[undeclared_member\].*ancestor"):
        read_bundle_manifest(path)
    assert not (tmp_path / "objects").exists()


def test_decrypted_tar_screen_refuses_compression(tmp_path):
    from apps.backup.import_preflight import ImportPreflightError
    from apps.backup.import_preflight_bundle import read_bundle_manifest

    path = tmp_path / "archive.tar"
    with tarfile.open(path, "w:gz") as archive:
        member = tarfile.TarInfo("manifest.json")
        member.size = 2
        archive.addfile(member, BytesIO(b"{}"))
    with pytest.raises(ImportPreflightError, match=r"\[component_policy\].*unreadable"):
        read_bundle_manifest(path)


@pytest.mark.parametrize("label,limit", [("manifest", 64 * 1024 * 1024), ("continuity-secret", 1024 * 1024)])
def test_metadata_size_limit_is_checked_before_the_member_is_read(label, limit):
    from apps.backup.import_preflight import ImportPreflightError
    from apps.backup.import_preflight_bundle import _read_member_json

    member = tarfile.TarInfo("metadata.json")
    member.size = limit + 1
    archive = SimpleNamespace(extractfile=lambda *_: pytest.fail("oversize metadata reached the reader"))
    with pytest.raises(ImportPreflightError, match=r"\[component_policy\].*exceeds its size limit"):
        _read_member_json(archive, member, label)


def test_staging_snapshot_must_match_the_ledger_before_final_put(monkeypatch):
    def promote(client, *, validate, **kwargs):
        validate(BytesIO(b"replacement"), len(b"replacement"))
        pytest.fail("mismatched preview reached the final PUT")

    monkeypatch.setattr(storage, "private_client", lambda: SimpleNamespace(
        head_object=lambda **kwargs: {"ContentLength": len(b"replacement")},
    ))
    monkeypatch.setattr(storage_promotion, "promote", promote)
    with pytest.raises(storage.BackupVerificationError, match="digest changed before promotion"):
        storage.create_final_from_staging("staging", "final", expected_size=len(b"replacement"),
                                          expected_sha256=hashlib.sha256(b"other bytes").hexdigest())


@pytest.mark.skipif(os.name != "posix", reason="requires host shell and POSIX link semantics")
@pytest.mark.parametrize("link", ["symbolic", "hard"])
def test_staged_host_bundle_refuses_linked_helpers_before_install(tmp_path, link):
    script = ROOT / "scripts" / "install-host-bundle.sh"
    if not script.exists():
        pytest.skip("Host scripts are absent from the backend test image.")
    source = tmp_path / "outside"
    source.write_bytes(b"helper")
    helper = tmp_path / "staged" / "scripts" / "helper.sh"
    helper.parent.mkdir(parents=True)
    if link == "symbolic":
        helper.symlink_to(source)
    else:
        helper.hardlink_to(source)
    command = """
source "$1"
die() { echo "$*" >&2; exit 94; }
host_bundle_files() { HOST_BUNDLE_FILES=(scripts/helper.sh); }
validate_host_bundle "$2"
"""
    result = subprocess.run(["bash", "-c", command, "test", str(script), str(tmp_path / "staged")],
                            capture_output=True, timeout=10, check=False)
    assert result.returncode == 94
    assert b"regular standalone scripts/helper.sh" in result.stderr


def _restore(stage):
    archive = BackupArchive.objects.create(scope="deployment", object_key=f"archive/{uuid4()}.age")
    return RestoreOperation.objects.create(archive=archive, stage=stage, kind="rollback_in_place")


def _rollback_row(restore, space):
    return RestoreRollbackObject.objects.create(
        restore=restore, makerspace=space, bucket_kind="private", size_bytes=31,
        source_key=f"source/{uuid4()}", copy_key=f"rollback/{uuid4()}",
        expires_at=timezone.now() - timedelta(seconds=1),
    )


@pytest.mark.django_db(transaction=True)
def test_acknowledged_quarantine_pointer_does_not_prevent_rollback_expiry(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    restore = _restore("restored_quarantined")
    row = _rollback_row(restore, make_space("fx-l-acknowledged"))
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": restore})
    deleted = []
    monkeypatch.setattr(storage, "client", object)
    monkeypatch.setattr(object_restore, "delete_all_versions", lambda _client, **kw: deleted.append(kw["key"]))

    assert object_restore.cleanup_expired_rollback_objects() == 1
    assert deleted == [row.copy_key]
    assert not RestoreRollbackObject.objects.filter(pk=row.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_direct_cleanup_uses_the_current_db_stage_and_keeps_inflight_copy(monkeypatch):
    restore = _restore("completed")
    row = _rollback_row(restore, make_space("fx-l-stale-cleanup"))
    RestoreOperation.objects.filter(pk=restore.pk).update(stage="quiesced")
    monkeypatch.setattr(storage, "client", lambda: pytest.fail("an in-flight restore reached storage"))
    assert object_restore.cleanup_rollback_objects(restore) == 0
    assert RestoreRollbackObject.objects.filter(pk=row.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_cleanup_scans_past_frozen_tenant_without_deleting_or_crediting(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    restore = _restore("completed")
    frozen, live = make_space("fx-l-frozen-cleanup"), make_space("fx-l-live-cleanup")
    archived, due = _rollback_row(restore, frozen), _rollback_row(restore, live)
    limits.add_storage(frozen, 31)
    limits.add_storage(live, 31)
    close_gate(frozen, make_actor())
    deleted = []
    monkeypatch.setattr(storage, "client", object)
    monkeypatch.setattr(object_restore, "delete_all_versions", lambda _client, **kw: deleted.append(kw["key"]))

    assert object_restore.cleanup_expired_rollback_objects(limit=1) == 0
    assert deleted == []
    assert object_restore.cleanup_expired_rollback_objects(limit=1) == 1
    frozen.refresh_from_db()
    live.refresh_from_db()
    assert (frozen.storage_bytes_used, live.storage_bytes_used) == (31, 0)
    assert deleted == [due.copy_key]
    assert RestoreRollbackObject.objects.filter(pk=archived.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_expired_inflight_upload_retires_job_before_its_bytes_can_be_deleted(monkeypatch, tmp_path):
    actor = make_actor()
    space = make_space("fx-l-upload-purge-race")
    job = DataExportJob.objects.create(
        makerspace=space, requested_by=actor, status="running", object_key=f"data-exports/{uuid4()}.zip",
        deadline_at=timezone.now() + timedelta(minutes=5), expires_at=timezone.now() + timedelta(days=1),
    )
    deleted = []
    monkeypatch.setattr(export_storage, "delete_object", lambda key: deleted.append(key) or True)

    def upload(*args):
        expired = timezone.now() - timedelta(seconds=1)
        jobs = DataExportJob.objects.filter(pk=job.pk)
        jobs.update(deadline_at=expired, expires_at=expired)
        assert tasks.recover_expired_job(jobs, job.pk)
        job.refresh_from_db()
        assert (job.status, job.failure_code) == ("failed", "deadline_exceeded")
        assert tasks.purge_expired_exports_task.run()["deleted"] == 0
        assert deleted == []

    monkeypatch.setattr(export_storage, "_upload_archive_bytes", upload)
    export_storage.upload_archive(job.object_key, tmp_path / "archive")
    assert tasks.purge_expired_exports_task.run()["deleted"] == 1
    assert deleted == [job.object_key]


@pytest.mark.django_db
def test_unavailable_superadmin_cannot_register_an_import(monkeypatch):
    actor = make_actor()
    User.objects.filter(pk=actor.pk).update(access_status=User.AccessStatus.SUSPENDED)
    monkeypatch.setattr(storage, "upload_archive", lambda *args: pytest.fail("inactive user reached archive storage"))
    with pytest.raises(CommandError, match="existing superadmin"):
        call_command("import_backup_archive", username=actor.username, encrypted_file="unused",
                     bundle="unused", manifest="unused", continuity_secrets="unused", stdout=StringIO())
    assert not BackupArchive.objects.exists()


@pytest.mark.django_db
def test_provider_failure_audits_the_rollback_outcome_without_raw_text(monkeypatch):
    restore = _restore("rolling_back")

    def unavailable(*args):
        raise RuntimeError("private provider credential")

    monkeypatch.setattr("apps.backup.management.commands.backup_control.rollback_objects", unavailable)
    with pytest.raises(RuntimeError, match="private provider credential"):
        call_command("backup_control", "rollback-objects", str(restore.pk))
    event = AuditLog.objects.get(action="backup.rollback_objects_attempted", target_id=str(restore.pk))
    assert event.meta == {"outcome": "failed"}
