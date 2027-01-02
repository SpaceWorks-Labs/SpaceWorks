"""Backups that never started: the lock was taken, or their job was lost.

The five-minute sweep sends a person's backup again once no other backup or restore is running. Two senders are
harmless: only one worker can claim a PENDING row. A row that was deleted or already ended is never brought back.
"""

import logging
from datetime import timedelta

from django.utils import timezone

from apps.backup.models import BackupArchive, BackupRun, PlatformBackupSettings
from apps.backup.operation_lock import OperationLockUnavailable, deployment_operation_lock
from apps.backup.services_archive_failures import _fail_archive
from apps.operations.sweep_isolation import keep_going
from apps.operations.sweep_isolation import note_failure


logger = logging.getLogger(__name__)
#: How long a new row is left to the job that was queued with it.
GRACE = timedelta(minutes=5)
#: A backup that could not start within this long ends as failed.
LIMIT = timedelta(hours=24)
SEND_AT_ONCE = 10
_NOT_STARTED = "The backup could not start. Start the backup again."


def sweep_waiting_archives():
    """Fail the waiting rows nobody will build, then send those a person is still waiting for, oldest first.

    All of them (up to ten), so one that cannot start never holds back the others.
    """
    now = timezone.now()
    waiting = BackupArchive.objects.filter(
        status=BackupArchive.Status.PENDING, build_holder__isnull=True, created_at__lt=now - GRACE,
    ).select_related("backup_run").order_by("created_at", "pk")
    # A space's nightly row belongs to the nightly scheduler, which takes the same row again every night.
    if PlatformBackupSettings.objects.filter(pk=1, automatic_backups_enabled=True).exists():
        waiting = waiting.exclude(trigger=BackupArchive.Trigger.NIGHTLY)
    again = []
    for archive in waiting[:100]:
        run = archive.backup_run
        if run is not None and run.status in (BackupRun.Status.PENDING, BackupRun.Status.RUNNING):
            continue  # its scheduled run is building it
        # A safety copy or a run's archive has nobody left to use it once its restore or run has given up.
        abandoned = run is not None or archive.trigger != BackupArchive.Trigger.ON_DEMAND
        if abandoned or archive.created_at < now - LIMIT:
            with keep_going("backup.waiting_archives", archive_id=str(archive.pk)):
                _fail_archive(archive.pk, None, _NOT_STARTED, expected_status=BackupArchive.Status.PENDING)
        elif len(again) < SEND_AT_ONCE:
            again.append(archive.pk)
    return _send_again(again) if again else False


def _send_again(archive_ids):
    from apps.backup.tasks import run_backup_archive_task

    try:
        with deployment_operation_lock():
            pass  # only a look: the build takes the lock itself
    except OperationLockUnavailable:
        return False
    sent = False
    for archive_id in archive_ids:
        try:
            run_backup_archive_task.delay(str(archive_id))
            sent = True
        except Exception as exc:  # the broker is away for this one: the next tick tries again
            note_failure("backup.send_again", exc)
            logger.warning("backup_archive_requeue_failed", exc_info=True, extra={"archive_id": str(archive_id)})
    return sent
