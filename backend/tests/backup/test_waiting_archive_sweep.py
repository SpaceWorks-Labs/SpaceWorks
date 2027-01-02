"""A backup refused the lock is sent again when the lock is free, and ends as failed after a day."""

import uuid
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.backup import services_pending, tasks
from apps.backup.models import BackupArchive, BackupRun, PlatformBackupSettings
from apps.backup.operation_lock import deployment_operation_lock
from apps.backup.space_backup_schedule import schedule_overview
from apps.makerspaces.models import Makerspace


pytestmark = pytest.mark.django_db
Status, Trigger = BackupArchive.Status, BackupArchive.Trigger


@pytest.fixture
def sent(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = str(tmp_path / "work")
    ids = []
    monkeypatch.setattr(tasks.run_backup_archive_task, "delay", ids.append)
    return ids


def _archive(age=timedelta(minutes=10), *, trigger=Trigger.ON_DEMAND, status=Status.PENDING, run=None, space=None):
    archive_id = uuid.uuid4()
    space = space or Makerspace.objects.create(name="Wait", slug=f"wait-{archive_id.hex[:8]}")
    BackupArchive.objects.create(
        id=archive_id, scope=BackupArchive.Scope.MAKERSPACE, makerspace=space, status=status, trigger=trigger,
        backup_run=run, object_key=f"backup-archives/makerspace/{archive_id}.tar.age")
    BackupArchive.objects.filter(pk=archive_id).update(created_at=timezone.now() - age)
    return BackupArchive.objects.get(pk=archive_id)


def _status(archive):
    archive.refresh_from_db()
    return archive.status


def test_every_waiting_backup_is_sent_again_oldest_first_once_the_lock_is_free(sent):
    newer, older = _archive(), _archive(timedelta(hours=2))
    fresh = _archive(timedelta(seconds=30))

    with deployment_operation_lock():
        assert services_pending.sweep_waiting_archives() is False
    assert sent == []

    assert services_pending.sweep_waiting_archives() is True
    assert sent == [str(older.pk), str(newer.pk)]  # one that cannot start holds back no other
    assert {_status(row) for row in (newer, older, fresh)} == {Status.PENDING}


def test_after_a_day_it_ends_as_failed_with_a_plain_message(sent):
    archive = _archive(timedelta(hours=25))

    with deployment_operation_lock():
        services_pending.sweep_waiting_archives()

    assert _status(archive) == Status.FAILED
    assert archive.failure_detail == services_pending._NOT_STARTED
    assert sent == []


def test_ended_and_deleted_rows_never_come_back(sent):
    failed = _archive(status=Status.FAILED)
    deleted = _archive()
    deleted.delete()

    services_pending.sweep_waiting_archives()

    assert sent == [] and _status(failed) == Status.FAILED


def test_a_safety_copy_and_a_finished_runs_archive_are_failed_not_sent(sent):
    safety = _archive(trigger=Trigger.SAFETY)
    orphan = _archive(run=BackupRun.objects.create(
        status=BackupRun.Status.FAILED, flag_snapshot={}, cohort_at=timezone.now()))

    services_pending.sweep_waiting_archives()

    assert [_status(safety), _status(orphan)] == [Status.FAILED, Status.FAILED]
    assert sent == []


def test_a_nightly_row_stays_for_the_scheduler_and_counts_as_missed(sent):
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"automatic_backups_enabled": True})
    space = Makerspace.objects.create(name="Night", slug="wait-night")
    Makerspace.objects.filter(pk=space.pk).update(created_at=timezone.now() - timedelta(days=3))
    nightly = _archive(timedelta(days=2), trigger=Trigger.NIGHTLY, space=space)

    services_pending.sweep_waiting_archives()

    assert _status(nightly) == Status.PENDING and sent == []
    assert schedule_overview()["spaces_missed"] == 1
