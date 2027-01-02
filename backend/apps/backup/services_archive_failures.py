"""Holder-fenced archive failure transitions and stale-promotion cleanup."""

import logging

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.backup import storage
from apps.backup.artifact_ledger import ArtifactLedgerMismatch, mark_failed
from apps.backup.archive_builder import BackupBuildError
from apps.backup.models import BackupArchive, BackupArtifactLedger, PlatformBackupSettings
from apps.backup.operation_lock import OperationLockUnavailable, deployment_operation_lock
from apps.core.lock_order import lock_audited_rows
from apps.operations.sweep_isolation import keep_going


logger = logging.getLogger(__name__)


def _fail_archive(
    archive_or_id, holder_or_detail, detail=None, *, expected_status=None
):
    if isinstance(archive_or_id, BackupArchive):
        archive = archive_or_id
        holder = archive.build_holder
        message = holder_or_detail
        expected_status = expected_status or archive.status
        archive_id = archive.pk
    else:
        archive_id = archive_or_id
        holder = holder_or_detail
        message = detail
    won, cleanup = _commit_archive_failed(
        archive_id, holder, message, expected_status=expected_status
    )
    if not won:
        return False
    if holder is not None or cleanup:
        discard_upload_leftovers(archive_id, cleanup)
    return True


@transaction.atomic
def _commit_archive_failed(archive_id, holder, detail, *, expected_status):
    holder_filter = (
        {"build_holder": holder}
        if holder is not None
        else {"build_holder__isnull": True}
    )
    candidates = BackupArchive.objects.filter(
        pk=archive_id, status=expected_status, **holder_filter
    )
    archive = lock_audited_rows(candidates, role="lock_only").first()
    if archive is None:
        return False, ()
    ledger = BackupArtifactLedger.objects.select_for_update().filter(
        pk=archive.pk
    ).first()
    protected = {
        BackupArtifactLedger.State.AVAILABLE,
        BackupArtifactLedger.State.SUPERSEDED,
        BackupArtifactLedger.State.BYTES_DELETED,
        BackupArtifactLedger.State.FINAL_VERIFIED,
    }
    if ledger and ledger.state in protected:
        return False, ()
    if ledger:
        mark_failed(ledger.artifact_id, "archive_run_failed")
    message = str(detail).strip()[:500]
    archive.status = BackupArchive.Status.FAILED
    archive.failure_detail = message
    archive.completed_at = timezone.now()
    archive.download_token_digest = ""
    archive.download_token_expires_at = None
    archive.save()
    from apps.integrations.operation_failure_hooks import backup
    backup(archive)
    if archive.scope == BackupArchive.Scope.DEPLOYMENT:
        PlatformBackupSettings.objects.update_or_create(pk=1, defaults={"last_error": message})
    audit.record(
        archive.requested_by,
        "backup.archive_failed",
        makerspace=archive.makerspace,
        target=archive,
        meta={"scope": archive.scope, "failure_detail": message},
    )
    cleanup = (
        (ledger.staging_locator, ledger.final_locator)
        if ledger
        else ((archive.object_key,) if holder is not None else ())
    )
    return True, cleanup


def end_unstarted_nightly(archive_id, exc):
    """A space's nightly that broke before it was claimed ends as failed and waits for its next night.

    Left PENDING it would take one of the few places of every tick. A busy lock or a restore is no fault of the row.
    """
    if isinstance(exc, (OperationLockUnavailable, BackupBuildError)):
        return
    if BackupArchive.objects.filter(pk=archive_id, scope=BackupArchive.Scope.MAKERSPACE,
                                    trigger=BackupArchive.Trigger.NIGHTLY).exists():
        with keep_going("backup.nightly_unstarted", archive_id=str(archive_id)):
            _fail_archive(archive_id, None, _safe_failure_detail(exc), expected_status=BackupArchive.Status.PENDING)


def fail_archive_dispatch(archive, exc):
    logger.exception(
        "backup_archive_dispatch_failed",
        exc_info=exc,
        extra={"archive_id": str(archive.pk)},
    )
    return _fail_archive(
        archive.pk,
        None,
        "The backup worker could not accept the job.",
        expected_status=BackupArchive.Status.PENDING,
    )


#: States only a live builder leaves again. Every build holds the deployment operation lock from before it claims
#: a row, and the lock is freed when its process dies: whoever holds it knows these rows have no worker.
_BUILDING = (BackupArchive.Status.RUNNING, BackupArchive.Status.PROMOTING)
_WORKER_STOPPED = "The backup worker stopped before it finished. Start the backup again."


def being_built(archive_id):
    return BackupArchive.objects.filter(pk=archive_id, status__in=_BUILDING).exists()


def sweep_dead_builds_when_idle():
    """The periodic sweep, which starts without the lock. A build that is still running keeps it busy."""
    if not BackupArchive.objects.filter(status__in=_BUILDING).exists():
        return 0
    try:
        with deployment_operation_lock():
            return sweep_stale_promotions()
    except OperationLockUnavailable:
        return 0


def discard_upload_leftovers(archive_id, locators=()):
    """What a build left in storage; the final file too when its row failed before it was ever finished.

    A finished file (``archive_sha256`` set) is deleted by retention or a person only, whatever its status now.
    A FAILED row keeps ``staging_object_key`` until all of it is gone, so a refused delete is tried again.
    """
    removed = storage.delete_archive_prefix(_staging_prefix(archive_id))
    failed = _never_finished().filter(pk=archive_id)
    for key in dict.fromkeys([*locators, *failed.values_list("object_key", flat=True)]):
        if key:
            removed = storage.delete_archive(key) and removed
    owed = None if removed else f"{_staging_prefix(archive_id)}owed"
    with transaction.atomic():
        lock_audited_rows(failed, role="lock_only").update(staging_object_key=owed, updated_at=timezone.now())


def _never_finished():
    """Failed rows whose build never became available: the only ones whose final file is nobody's."""
    return BackupArchive.objects.filter(status=BackupArchive.Status.FAILED, archive_sha256="")


def retry_owed_removals(*, batch_size=20):
    """Failed rows whose files storage has not let go of yet, the longest untried first."""
    owed = _never_finished().filter(staging_object_key__isnull=False)
    for archive_id, key in list(owed.order_by("updated_at", "pk").values_list("pk", "staging_object_key")[:batch_size]):
        with keep_going("backup.failed_files", archive_id=str(archive_id)):
            with transaction.atomic():  # first, so one that always raises goes to the back of the queue
                lock_audited_rows(owed.filter(pk=archive_id), role="lock_only").update(updated_at=timezone.now())
            discard_upload_leftovers(archive_id, (key,))


def sweep_stale_promotions(*, batch_size=100):
    """End the builds whose worker is gone. The caller holds the deployment operation lock."""
    stale = list(
        BackupArchive.objects.filter(status__in=_BUILDING)
        .order_by("pk")
        .values_list("pk", "build_holder", "status")[:batch_size]
    )
    ended = 0
    for archive_id, holder, status in stale:
        with keep_going("backup.dead_builds", archive_id=str(archive_id)):
            ended += bool(_fail_archive(archive_id, holder, _WORKER_STOPPED, expected_status=status))
    return ended


def _staging_prefix(archive_id):
    return f"backup-archives/staging/{archive_id}/"


def _safe_failure_detail(exc):
    if isinstance(
        exc,
        (
            BackupBuildError,
            storage.BackupStorageError,
            ArtifactLedgerMismatch,
            OperationLockUnavailable,
        ),
    ):
        return str(exc)[:500]
    return "The backup failed unexpectedly; inspect server logs."
