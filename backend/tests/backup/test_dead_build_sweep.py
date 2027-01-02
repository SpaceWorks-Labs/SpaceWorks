"""A backup whose worker died ends as failed; a living one is never touched, and a late one changes nothing."""

import uuid
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import services_archive_failures as failures
from apps.backup import services_archives
from apps.backup.archive_integrity import mark_damaged
from apps.backup.models import BackupArchive, MakerspaceRestoreOperation
from apps.backup.operation_lock import deployment_operation_lock
from apps.makerspaces.models import Makerspace
from apps.tenant_migration.models import SourceMigrationGate


pytestmark = pytest.mark.django_db


@pytest.fixture
def deleted(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = str(tmp_path / "work")
    keys = []
    for name in ("delete_archive", "delete_archive_prefix"):
        monkeypatch.setattr(failures.storage, name, lambda key: keys.append(key) or True)
    return keys


def _archive(status=BackupArchive.Status.RUNNING):
    archive_id, holder = uuid.uuid4(), uuid.uuid4()
    return BackupArchive.objects.create(
        id=archive_id, scope=BackupArchive.Scope.MAKERSPACE, makerspace=Makerspace.objects.create(name="Dead", slug=f"dead-{archive_id.hex[:8]}"),
        status=status, build_holder=None if status == BackupArchive.Status.PENDING else holder,
        object_key=f"backup-archives/makerspace/{archive_id}.tar.age")


def _staging(archive):
    return f"backup-archives/staging/{archive.pk}/"


@pytest.mark.parametrize("status", [BackupArchive.Status.RUNNING, BackupArchive.Status.PROMOTING])
def test_a_build_nobody_holds_the_lock_for_is_failed_and_its_files_removed(deleted, status):
    dead, waiting = _archive(status), _archive(BackupArchive.Status.PENDING)

    assert failures.sweep_dead_builds_when_idle() == 1

    dead.refresh_from_db()
    waiting.refresh_from_db()
    assert (dead.status, dead.failure_detail) == (BackupArchive.Status.FAILED, failures._WORKER_STOPPED)
    assert waiting.status == BackupArchive.Status.PENDING
    assert _staging(dead) in deleted and dead.object_key in deleted


def test_a_build_that_holds_the_lock_is_left_alone_however_old(deleted):
    archive = _archive()
    BackupArchive.objects.filter(pk=archive.pk).update(started_at="2000-01-01T00:00:00Z")

    with deployment_operation_lock():
        assert failures.sweep_dead_builds_when_idle() == 0

    archive.refresh_from_db()
    assert archive.status == BackupArchive.Status.RUNNING
    assert deleted == []


def test_a_late_worker_can_neither_promote_nor_complete_a_failed_row(deleted):
    archive = _archive()
    holder = archive.build_holder
    failures.sweep_dead_builds_when_idle()
    deleted.clear()

    assert services_archives._claim_promotion(archive.pk, holder) is False
    assert services_archives._complete_archive(archive.pk, holder, {}, 1, "0" * 64) is False

    archive.refresh_from_db()
    assert archive.status == BackupArchive.Status.FAILED
    assert deleted == [_staging(archive), archive.object_key]


def test_a_worker_that_wakes_after_the_sweep_removes_its_upload(deleted, monkeypatch, tmp_path):
    archive = _archive(BackupArchive.Status.PENDING)
    built = tmp_path / "built.tar.age"
    built.write_bytes(b"x")

    def build_while_being_swept(row):
        failures.sweep_stale_promotions()  # as if this worker had been taken for dead
        return str(built), {}, SimpleNamespace(cleanup=lambda: None), "0" * 64

    monkeypatch.setattr(services_archives, "build_archive", build_while_being_swept)
    for name in ("upload_staging", "stream_verify"):
        monkeypatch.setattr(services_archives.storage, name, lambda *args, **kwargs: None)
    monkeypatch.setattr(services_archives.storage, "create_final_from_staging",
                        lambda *args, **_more: pytest.fail("a failed archive must not be promoted"))

    services_archives._run_archive_locked(archive.pk)

    archive.refresh_from_db()
    assert (archive.status, archive.failure_detail) == (BackupArchive.Status.FAILED, failures._WORKER_STOPPED)
    assert deleted[-2:] == [_staging(archive), archive.object_key]


def test_the_five_minute_task_runs_the_sweep(deleted):
    from apps.backup.tasks_space_restore import resume_space_restores_task

    archive = _archive()
    resume_space_restores_task.run()

    archive.refresh_from_db()
    assert archive.status == BackupArchive.Status.FAILED


def test_a_refused_delete_stays_owed_and_is_tried_again(deleted, monkeypatch):
    first, second = _archive(), _archive()
    working = failures.storage.delete_archive
    monkeypatch.setattr(failures.storage, "delete_archive", lambda key: False)

    assert failures.sweep_dead_builds_when_idle() == 2  # one row's storage never stops the next

    owed = BackupArchive.objects.filter(status=BackupArchive.Status.FAILED, staging_object_key__isnull=False)
    assert owed.count() == 2
    monkeypatch.setattr(failures.storage, "delete_archive", working)
    deleted.clear()
    failures.retry_owed_removals()

    assert owed.count() == 0 and {first.object_key, second.object_key} <= set(deleted)
    deleted.clear()
    failures.retry_owed_removals()
    assert deleted == []


def test_a_delete_that_raises_does_not_skip_the_other_rows(deleted, monkeypatch):
    first, second = _archive(), _archive()

    def refuse_first(key):
        if key == first.object_key:
            raise RuntimeError("storage is away")
        return True

    monkeypatch.setattr(failures.storage, "delete_archive", refuse_first)
    failures.sweep_dead_builds_when_idle()

    second.refresh_from_db()
    assert second.status == BackupArchive.Status.FAILED and second.staging_object_key is None


def _finished_then_damaged(*, old_key_left):
    """A build that completed, then was condemned by the read-back; old rows still carry the staging key."""
    archive = _archive(BackupArchive.Status.PROMOTING)
    BackupArchive.objects.filter(pk=archive.pk).update(staging_object_key=f"{_staging(archive)}x.tar.age")
    services_archives._commit_archive_available(archive.pk, archive.build_holder, {}, 1, "0" * 64)
    archive.refresh_from_db()
    assert (archive.status, archive.staging_object_key) == (BackupArchive.Status.AVAILABLE, None)
    mark_damaged(archive)
    if old_key_left:
        BackupArchive.objects.filter(pk=archive.pk).update(staging_object_key=f"{_staging(archive)}x.tar.age")
    archive.refresh_from_db()
    assert archive.status == BackupArchive.Status.FAILED
    return archive


@pytest.mark.parametrize("old_key_left", [False, True])
def test_a_finished_backup_marked_damaged_keeps_its_file(deleted, old_key_left):
    archive = _finished_then_damaged(old_key_left=old_key_left)
    deleted.clear()

    failures.retry_owed_removals()
    failures.discard_upload_leftovers(archive.pk)  # a late worker of the same row

    assert archive.object_key not in deleted


def test_a_backup_damaged_during_a_restore_keeps_its_file(deleted):
    archive = _finished_then_damaged(old_key_left=True)
    MakerspaceRestoreOperation.objects.create(makerspace=archive.makerspace, archive=archive)
    deleted.clear()

    failures.retry_owed_removals()

    assert deleted == []


def test_a_true_leftover_of_an_unfinished_build_is_still_removed(deleted):
    archive = _archive()
    BackupArchive.objects.filter(pk=archive.pk).update(
        status=BackupArchive.Status.FAILED, staging_object_key=f"{_staging(archive)}x.tar.age")

    failures.retry_owed_removals()

    assert archive.object_key in deleted


@pytest.mark.parametrize("state", ["quiesced", "migrated_out"])
def test_the_clean_up_of_a_closed_space_touches_only_its_own_row_and_files(deleted, state):
    """The write guard admits this clean-up while the space is closed or has moved out, under exactly this condition."""
    dead = _archive()
    space = dead.makerspace
    finished = _archive(BackupArchive.Status.PROMOTING)
    BackupArchive.objects.filter(pk=finished.pk).update(makerspace=space)
    services_archives._commit_archive_available(finished.pk, finished.build_holder, {}, 1, "0" * 64)
    other = _archive(BackupArchive.Status.PENDING)
    BackupArchive.objects.filter(pk=dead.pk).update(
        status=BackupArchive.Status.FAILED, staging_object_key=f"{_staging(dead)}x.tar.age")
    now = timezone.now()
    SourceMigrationGate.objects.update_or_create(makerspace=space, defaults={
        "state": state, "owner_id": SourceMigrationGate.new_owner_id(),
        "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1)})
    deleted.clear()

    def others():
        return (list(BackupArchive.objects.exclude(pk=dead.pk).order_by("pk").values()),
                Makerspace.objects.filter(pk=space.pk).values().get(), AuditLog.objects.count())

    kept, before = others(), BackupArchive.objects.filter(pk=dead.pk).values().get()
    with CaptureQueriesContext(connection) as queries:
        failures.retry_owed_removals()

    written = {row["sql"].split()[1].strip('"') for row in queries if row["sql"].startswith("UPDATE")}
    assert written == {"backup_backuparchive"}
    assert not [row["sql"] for row in queries if row["sql"].startswith(("INSERT", "DELETE"))]
    assert others() == kept
    after = BackupArchive.objects.filter(pk=dead.pk).values().get()
    assert {key for key in after if after[key] != before[key]} == {"staging_object_key", "updated_at"}
    assert set(deleted) == {_staging(dead), f"{_staging(dead)}x.tar.age", dead.object_key}
    assert not {finished.object_key, other.object_key} & set(deleted)
