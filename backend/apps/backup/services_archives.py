"""Archive request, build, promotion, and failure lifecycles."""

from django.utils.translation import gettext
import logging
import os
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_audited_rows, lock_makerspace
from apps.audit import services as audit
from apps.backup import space_pause, storage
from apps.backup.artifact_protocol import upload_verify_and_promote
from apps.backup.archive_builder import build_archive
from apps.backup.models import (
    BackupArchive,
    BackupRun,
    PlatformBackupSettings,
)
from apps.backup.operation_lock import deployment_operation_lock
from apps.backup.moved_spaces import backed_up_here
from apps.backup.operator_notice import notify_files_missing
from apps.backup.retention import archive_expires_at
from apps.backup.runs import BackupRunHolderMismatchError
from apps.backup.nightly_turns import give_back, give_back_if_locked
from apps.backup.services_archive_failures import (
    _fail_archive,
    _safe_failure_detail,
    being_built, discard_upload_leftovers,
    fail_archive_dispatch,
    sweep_stale_promotions,
)
from apps.backup.services_lease import _claim_lease, _release_lease
from apps.backup.space_restore_plan import FORMAT as SPACE_FORMAT
from apps.operations.sweep_isolation import keep_going


logger = logging.getLogger(__name__)
_operation_held = ContextVar("archives_together_operation", default=False)


def create_archive(
    actor,
    *,
    scope,
    makerspace=None,
    backup_run=None,
    trigger=BackupArchive.Trigger.ON_DEMAND,
):
    from .cloud_operations import require_deployment_archive
    require_deployment_archive(scope)
    from .cloud_operations import require_managed_tenant_capture
    require_managed_tenant_capture()
    if scope == BackupArchive.Scope.DEPLOYMENT and makerspace is not None:
        raise ValidationError(gettext("A deployment archive cannot be scoped to a makerspace."))
    if scope == BackupArchive.Scope.MAKERSPACE and makerspace is None:
        raise ValidationError(gettext("A makerspace archive requires a makerspace."))
    with transaction.atomic():
        locked_run = _lock_archive_run(backup_run)
        if makerspace is not None:
            makerspace = backed_up_here(lock_makerspace(makerspace.pk, role="lock_only"))
            if (
                locked_run is not None
                and str(makerspace.pk) not in locked_run.flag_snapshot
            ):
                raise ValidationError(
                    gettext("The makerspace is not in the backup run cohort.")
                )
        archive_id = uuid.uuid4()
        archive = BackupArchive.objects.create(
            id=archive_id,
            scope=scope,
            makerspace=makerspace,
            requested_by=actor,
            backup_run=locked_run,
            object_key=f"backup-archives/{scope}/{archive_id}.tar.age",
            trigger=trigger,
            format=SPACE_FORMAT if scope == BackupArchive.Scope.MAKERSPACE else "",
        )
        audit.record(
            actor,
            "backup.archive_requested",
            makerspace=makerspace,
            target=archive,
            meta={"scope": scope, "trigger": trigger, "archives_outside_purge_guarantee": True},
        )
    return archive


def _lock_archive_run(run):
    if run is None:
        return None
    locked = BackupRun.objects.select_for_update().get(pk=run.pk)
    if run.holder is None or locked.holder != run.holder:
        raise BackupRunHolderMismatchError(
            "Backup archive creation refused because the run holder does not match."
        )
    if locked.status not in (BackupRun.Status.PENDING, BackupRun.Status.RUNNING):
        raise ValidationError(gettext("A terminal backup run cannot create another archive."))
    return locked


def run_archive(archive_id):
    try:
        from .cloud_operations import require_deployment_archive
        scope = BackupArchive.objects.filter(pk=archive_id).values_list("scope", flat=True).first()
        require_deployment_archive(scope)
        with _archive_operation():
            return _run_guarded_archive(archive_id)
    except Exception as exc:
        logger.exception("backup_archive_failed", extra={"archive_id": str(archive_id)})
        give_back_if_locked(archive_id, exc)
        return BackupArchive.objects.filter(pk=archive_id).first()


@contextmanager
def archives_together(archives):
    """Run several one-space archives under one lock; their spaces close together and wait once."""
    with _archive_operation():
        space_pause.reopen_abandoned()
        token = _operation_held.set(True)
        try:
            with space_pause.together(archives):
                yield
        finally:
            _operation_held.reset(token)


@contextmanager
def _archive_operation():
    if _operation_held.get():
        yield
        return
    with deployment_operation_lock() as guard:
        from .cloud_continuity import operation_guard
        with operation_guard(guard):
            yield


def _run_guarded_archive(archive_id):
    sweep_stale_promotions()
    space_pause.reopen_abandoned()
    return _run_archive_locked(archive_id)


def _run_archive_locked(archive_id, *, manage_lease=True, lease_holder=None):
    build_holder = uuid.uuid4()
    lease_holder = lease_holder or uuid.uuid4()
    archive = None
    expected_status = BackupArchive.Status.RUNNING
    tempdir = None
    lease_claimed = False
    try:
        if manage_lease:
            lease_claimed = _claim_lease(lease_holder)
            if not lease_claimed:
                give_back(archive_id)  # a killed worker's lease lasts for hours: no attempt of this space
                raise RuntimeError("Another backup already holds the deployment lease.")
        archive = _claim_archive(archive_id, build_holder)
        if archive is None:
            return BackupArchive.objects.filter(pk=archive_id).first()
        from .cloud_continuity import guarded_effect
        build = guarded_effect(build_archive, archive)
        encrypted, manifest, tempdir, archive_sha256 = build
        size = os.path.getsize(encrypted)
        if archive.scope == BackupArchive.Scope.DEPLOYMENT:
            if not _claim_promotion(archive.pk, build_holder):
                return BackupArchive.objects.get(pk=archive_id)
            expected_status = BackupArchive.Status.PROMOTING
            upload_verify_and_promote(archive, build, size)
        else:
            guarded_effect(storage.upload_staging, archive.staging_object_key, encrypted)
            guarded_effect(storage.stream_verify,
                archive.staging_object_key,
                expected_size=size,
                expected_sha256=archive_sha256,
            )
            if not _claim_promotion(archive.pk, build_holder):
                discard_upload_leftovers(archive.pk)
                return BackupArchive.objects.get(pk=archive_id)
            expected_status = BackupArchive.Status.PROMOTING
            guarded_effect(storage.create_final_from_staging,
                archive.staging_object_key, archive.object_key
            )
            guarded_effect(storage.stream_verify,
                archive.object_key,
                expected_size=size,
                expected_sha256=archive_sha256,
            )
            _complete_archive(
                archive.pk, build_holder, manifest, size, archive_sha256
            )
        return BackupArchive.objects.get(pk=archive_id)
    except Exception as exc:
        if archive is not None and not _fail_archive(
                archive.pk,
                build_holder,
                _safe_failure_detail(exc),
                expected_status=expected_status,
        ):
            with keep_going("backup.late_worker", archive_id=str(archive_id)):
                discard_upload_leftovers(archive.pk)  # somebody else ended the row: take back what we uploaded
        logger.exception(
            "backup_archive_build_failed", extra={"archive_id": str(archive_id)}
        )
        return BackupArchive.objects.filter(pk=archive_id).first()
    finally:
        if tempdir is not None:
            tempdir.cleanup()
        if manage_lease and lease_claimed:
            _release_lease(lease_holder)


@transaction.atomic
def _claim_archive(archive_id, holder):
    staging_key = f"backup-archives/staging/{archive_id}/{holder}.tar.age"
    claimed = lock_audited_rows(BackupArchive.objects.filter(
        pk=archive_id,
        status=BackupArchive.Status.PENDING,
        build_holder__isnull=True,
    ), role="lock_only").update(
        status=BackupArchive.Status.RUNNING,
        build_holder=holder,
        staging_object_key=staging_key,
        started_at=timezone.now(),
        failure_detail="",
        updated_at=timezone.now(),
    )
    if not claimed:
        logger.info("backup_archive_claim_lost", extra={"archive_id": str(archive_id)})
        return None
    return BackupArchive.objects.get(pk=archive_id)


@transaction.atomic
def _claim_promotion(archive_id, holder):
    claimed = lock_audited_rows(BackupArchive.objects.filter(
        pk=archive_id,
        status=BackupArchive.Status.RUNNING,
        build_holder=holder,
    ), role="lock_only").update(status=BackupArchive.Status.PROMOTING, updated_at=timezone.now())
    if not claimed:
        logger.warning(
            "backup_archive_promotion_claim_lost",
            extra={"archive_id": str(archive_id)},
        )
    return bool(claimed)


def _complete_archive(archive_id, holder, manifest, size, archive_sha256):
    won = _commit_archive_available(
        archive_id, holder, manifest, size, archive_sha256
    )
    if won or not being_built(archive_id):  # a late worker never touches another holder's running build
        discard_upload_leftovers(archive_id)
    return won


@transaction.atomic
def _commit_archive_available(archive_id, holder, manifest, size, archive_sha256):
    candidates = BackupArchive.objects.filter(
        pk=archive_id,
        status=BackupArchive.Status.PROMOTING,
        build_holder=holder,
    )
    archive = lock_audited_rows(candidates, role="lock_only").first()
    if archive is None:
        logger.warning(
            "backup_archive_completion_fence_lost",
            extra={"archive_id": str(archive_id)},
        )
        return False
    completed_at = timezone.now()
    archive.status = BackupArchive.Status.AVAILABLE
    archive.manifest = manifest
    archive.size_bytes = size
    archive.archive_sha256 = archive_sha256
    archive.staging_object_key = None  # nothing of a finished build is owed for removal
    archive.age_encrypted = True
    archive.completed_at = completed_at
    if archive.expires_at is None:
        archive.expires_at = archive_expires_at(archive, completed_at, PlatformBackupSettings.load().retention_days)
    archive.save()
    notify_files_missing(archive)
    if archive.backup_run_id is None:
        from apps.integrations.operation_failure_hooks import backup
        backup(archive)
    if archive.scope == BackupArchive.Scope.DEPLOYMENT and archive.backup_run_id is None:
        PlatformBackupSettings.objects.update_or_create(
            pk=1, defaults={"last_success_at": completed_at, "last_error": ""}
        )
    audit.record(
        archive.requested_by,
        "backup.archive_completed",
        makerspace=archive.makerspace,
        target=archive,
        meta={"scope": archive.scope, "size_bytes": size},
    )
    return True
