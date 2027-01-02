"""Retention keeps the last good backup, and a failed nightly reaches the operator (B16 F4, S3; decision 2202)."""

from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.backup import services_runs, storage
from apps.backup.models import BackupArchive, MakerspaceRestoreOperation, PlatformBackupSettings
from apps.backup.operation_lock import OperationLockUnavailable
from apps.backup.restore_services import request_restore
from apps.backup.services import purge_expired_archives
from apps.backup.services_access import issue_download_token
from apps.backup.space_backup_schedule import due_spaces, run_due_space_backups
from apps.integrations import operation_failure_hooks as hooks
from apps.makerspaces.models import Makerspace
from tests.backup.space_restore_helpers import make_user

pytestmark = [pytest.mark.django_db, pytest.mark.area_backup]


@pytest.fixture(autouse=True)
def no_bytes(monkeypatch):
    for name in ("delete_archive", "delete_archive_prefix"):
        monkeypatch.setattr(storage, name, lambda _key: True)
    monkeypatch.setattr(storage, "stream_verify", lambda _key, **_expected: None)


def _space(slug):
    return Makerspace.objects.create(name=slug.title(), slug=slug)


def _archive(space=None, *, days, trigger="nightly", status="available"):
    made = timezone.now() - timedelta(days=days)
    row = BackupArchive.objects.create(
        scope="makerspace" if space else "deployment", makerspace=space, trigger=trigger, status=status,
        object_key=f"backup-archives/last-good/{space and space.pk}-{days}-{trigger}-{status}.tar.age",
        completed_at=made, expires_at=made + timedelta(days=7) if status == "available" else None,
        manifest={"format": "unsupported"})
    BackupArchive.objects.filter(pk=row.pk).update(created_at=made)
    return row


def test_the_newest_good_archive_of_each_space_and_the_platform_outlives_its_expiry():
    one, two = _space("last-good-one"), _space("last-good-two")
    old, newest = _archive(one, days=40), _archive(one, days=30)
    other = _archive(two, days=60)
    platform_old, platform = _archive(days=50), _archive(days=45)
    _archive(one, days=1, status="failed")
    # Made today from an old whole-platform backup: it must not push the real one out.
    _archive(one, days=20, trigger="extracted")

    assert purge_expired_archives() == 3
    assert purge_expired_archives() == 0
    kept = set(BackupArchive.objects.filter(status="available").values_list("pk", flat=True))
    assert kept == {newest.pk, other.pk, platform.pk}
    assert not {old.pk, platform_old.pk} & kept

    raw, _until = issue_download_token(newest, make_user("last-good-admin"))
    assert raw


def test_a_newer_good_archive_releases_the_old_one():
    space = _space("last-good-replaced")
    old = _archive(space, days=40)
    assert purge_expired_archives() == 0
    _archive(space, days=0)
    assert purge_expired_archives() == 1
    assert not BackupArchive.objects.filter(pk=old.pk).exists()


@pytest.mark.parametrize("error_code, later_restore, purged", [
    ("integrity_check_failed", False, 0), ("objects_incomplete", False, 0), ("objects_incomplete", True, 1)])
def test_the_safety_copy_of_a_failed_restore_does_not_replace_the_backup(error_code, later_restore, purged):
    space, actor = _space("last-good-safety"), make_user("last-good-safety-admin")
    old = _archive(space, days=40)
    _archive(space, days=0, trigger="safety")
    if error_code == "objects_incomplete":
        _archive(space, days=0)  # even a new backup does not hold the files the restore still misses
    now = timezone.now()
    failed = {"makerspace": space, "archive": old, "requested_by": actor, "stage": "failed", "snapshot_at": now}
    MakerspaceRestoreOperation.objects.create(**failed, error_code=error_code, applied_at=now - timedelta(hours=1))
    if later_restore:
        MakerspaceRestoreOperation.objects.create(**failed, error_code="live_drift", applied_at=now)
    assert purge_expired_archives() == purged


def test_a_damaged_newer_backup_releases_nothing_and_alerts_once(monkeypatch):
    space = _space("last-good-damaged")
    old, newer = _archive(space, days=40), _archive(space, days=0)

    def unreachable(_key, **_expected):
        raise storage.BackupStorageError("no answer")

    monkeypatch.setattr(storage, "stream_verify", unreachable)
    assert purge_expired_archives() == 0 and _opened() == 0

    def damaged(_key, **_expected):
        raise storage.BackupVerificationError("not the recorded digest")

    monkeypatch.setattr(storage, "stream_verify", damaged)
    for _run in range(2):
        assert purge_expired_archives() == 0
    assert _opened() == 1
    newer.refresh_from_db()
    assert newer.status == "failed"
    raw, _until = issue_download_token(old, make_user("last-good-damaged-admin"))
    assert raw  # the older one is the last good backup again


def test_a_deleted_space_keeps_no_archive():
    archive = _archive(_space("last-good-deleted"), days=40)
    BackupArchive.objects.filter(pk=archive.pk).update(makerspace=None)
    assert purge_expired_archives() == 1


def _opened():
    return AuditLog.objects.filter(action="operations.failure_opened", meta__event__in=("backup_failed", "space_backup_failed")).count()


def _recovered():
    return AuditLog.objects.filter(action="operations.failure_recovered").count()


def test_a_nightly_run_that_cannot_start_alerts_the_operator_once(monkeypatch):
    @contextmanager
    def busy():
        raise OperationLockUnavailable("Another deployment operation is already running.")
        yield

    monkeypatch.setattr("apps.backup.cloud_operations.require_host", lambda _reason: None)
    monkeypatch.setattr(services_runs, "deployment_operation_lock", busy)
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": False})
    with pytest.raises(OperationLockUnavailable):
        services_runs.schedule_deployment_backup()
    assert _opened() == 0
    PlatformBackupSettings.objects.filter(pk=1).update(automatic_backups_enabled=True)
    for _attempt in range(2):
        with pytest.raises(OperationLockUnavailable):
            services_runs.schedule_deployment_backup()
    assert _opened() == 1
    from apps.integrations.operational_notice_settings import render
    alert = AuditLog.objects.get(action="operations.failure_alerted")
    reason = "The nightly backup did not start: another backup or restore was still running."
    assert reason in render(alert, "backup_failed")["text"]
    assert PlatformBackupSettings.objects.get(pk=1).last_error == reason


def test_one_good_space_backup_does_not_silence_other_failures():
    hooks.scheduled_backup_not_started("backup_busy")
    broken, fine = _space("alert-broken"), _space("alert-fine")
    hooks.backup(_archive(broken, days=1, status="failed"))
    assert _opened() == 2
    hooks.backup(_archive(fine, days=0))
    assert _recovered() == 0
    hooks.backup(_archive(broken, days=0))
    assert _recovered() == 1  # the spaces' incident; the platform's own failure stays open


def test_a_nightly_that_never_started_is_picked_up_by_the_next_tick(monkeypatch):
    space = _space("nightly-lost")
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})
    monkeypatch.setattr("apps.backup.space_pause.needed", lambda: False)
    monkeypatch.setattr("apps.backup.services.run_archive", lambda pk: BackupArchive.objects.get(pk=pk))
    assert run_due_space_backups() == 0  # another backup holds the lock: the archive stays pending
    waiting = BackupArchive.objects.get(makerspace=space, status="pending")
    assert [row.pk for row in due_spaces()] == [space.pk]
    ran = []

    def run(pk):
        ran.append(pk)
        now = timezone.now()  # an available archive always carries its expiry
        BackupArchive.objects.filter(pk=pk).update(status="available", completed_at=now,
                                                   expires_at=now + timedelta(days=7))
        return BackupArchive.objects.get(pk=pk)

    monkeypatch.setattr("apps.backup.services.run_archive", run)
    assert run_due_space_backups() == 1
    assert ran == [waiting.pk] and due_spaces() == []
    assert BackupArchive.objects.filter(makerspace=space).count() == 1


def test_a_nightly_built_a_night_late_counts_from_when_it_was_built():
    space = _space("nightly-late")
    late = _archive(space, days=2)
    BackupArchive.objects.filter(pk=late.pk).update(completed_at=timezone.now())
    assert due_spaces() == []


def test_the_failed_backup_of_one_space_is_named():
    from apps.integrations.operational_notice_settings import render
    hooks.backup(_archive(_space("alert-named"), days=0, status="failed"))
    receipt = AuditLog.objects.get(action="operations.failure_alerted")
    assert receipt.meta["event"] == "space_backup_failed" and receipt.makerspace_id is None
    assert render(receipt, "space_backup_failed")["subject"] == "Backup of Alert-Named failed"


def test_an_expired_last_good_platform_backup_can_still_be_restored(monkeypatch):
    from rest_framework.exceptions import ValidationError
    from apps.backup.digests import SUPPORTED_ARCHIVE_FORMATS
    archive = _archive(days=45)
    BackupArchive.objects.filter(pk=archive.pk).update(manifest={"format": sorted(SUPPORTED_ARCHIVE_FORMATS)[0]})
    monkeypatch.setattr("apps.backup.restore_services._locked_state",
                        lambda: (_ for _ in ()).throw(RuntimeError("past the archive checks")))
    actor = make_user("last-good-root")
    with pytest.raises(RuntimeError, match="past the archive checks"):
        request_restore(actor, archive, "rollback_in_place")
    _archive(days=0)
    with pytest.raises(ValidationError, match="not available"):
        request_restore(actor, archive, "rollback_in_place")
