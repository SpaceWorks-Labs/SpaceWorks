"""Celery entry points for per-space restore, plus the bounded resume sweep.

Requests dispatch the preview and apply steps straight away. The sweep picks up any
step whose dispatch was lost (and runs them brokerless on the free profile), one
operation per tick, and fails a step that was interrupted mid-way so the operator sees
it instead of a restore that never moves. It deletes files of removed rows that a finished
restore could not delete. It also reopens a space whose restore worker was
killed while the space was closed to writes, and one that a killed one-space backup left closed.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)
STALE_PREVIEW = timedelta(minutes=30)
STALE_APPLY = timedelta(hours=2)


@shared_task(bind=True, max_retries=0)
def run_space_restore_preview_task(self, op_id):
    from .space_restore_runner import run_preview
    op = run_preview(op_id)
    return bool(op and op.stage == "preview_ready")


@shared_task(bind=True, max_retries=0)
def run_space_restore_apply_task(self, op_id):
    from .space_restore_runner import run_apply
    op = run_apply(op_id)
    return bool(op and op.stage == "completed")


@shared_task(bind=True, max_retries=0)
def resume_space_restores_task(self):
    from apps.operations.sweep_isolation import keep_going

    from .models import MakerspaceRestoreOperation as Op
    from .space_restore_plan import SpaceRestoreError
    from .space_restore_runner import objects_incomplete, run_apply, run_preview
    from .space_restore_services import fail

    now = timezone.now()
    _reopen_abandoned_spaces(now)
    from .space_pause import reopen_abandoned_when_idle
    reopen_abandoned_when_idle()
    from .services_archive_failures import retry_owed_removals, sweep_dead_builds_when_idle
    sweep_dead_builds_when_idle()  # a backup whose worker died shows as failed, not as running for ever
    retry_owed_removals()
    from .services_pending import sweep_waiting_archives
    sweep_waiting_archives()  # and one refused the backup lock is started again, or ends as failed
    for op in Op.objects.filter(stage=Op.Stage.STAGING, updated_at__lt=now - STALE_PREVIEW)[:10]:
        with keep_going("backup.stale_restore_previews", closed_is_failure=True, restore_id=str(op.pk)):
            fail(op.pk, (Op.Stage.STAGING,), SpaceRestoreError("preview_interrupted", "The preview was interrupted."))
    for op in Op.objects.filter(stage=Op.Stage.APPLYING, applied_at__lt=now - STALE_APPLY)[:10]:
        error = objects_incomplete() if op.report.get("objects_pending") else SpaceRestoreError(
            "apply_interrupted", "The restore was interrupted; check the space and its safety backup.")
        with keep_going("backup.stale_restores", closed_is_failure=True, restore_id=str(op.pk)):
            fail(op.pk, (Op.Stage.APPLYING,), error)
    from .space_restore_leftovers import delete_what_was_left
    delete_what_was_left()
    queued = Op.objects.filter(stage=Op.Stage.REQUESTED, created_at__lt=now - timedelta(minutes=2)).first()
    if queued is not None:
        return bool(run_preview(queued.pk))
    waiting = Op.objects.filter(stage=Op.Stage.APPLYING, applied_at__isnull=True,
                                updated_at__lt=now - timedelta(minutes=2)).first()
    if waiting is not None:
        return bool(run_apply(waiting.pk))
    return False


def _reopen_abandoned_spaces(now):
    """Reopen source gates a killed restore left closed; a restore owns its gate by its own id.

    ``recover_expired`` proves the lease ran out and nobody holds the space's exclusive lock,
    so a restore that is still running, or another migration's gate, is never touched.
    """
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_errors import SourceMigrationRecoveryError
    from apps.tenant_migration.models import SourceMigrationGate
    from apps.tenant_migration.source_gate import recover_expired

    from .models import MakerspaceRestoreOperation as Op

    closed = SourceMigrationGate.objects.filter(
        state__in=(SourceMigrationGate.State.DRAINING, SourceMigrationGate.State.QUIESCED),
        lease_expires_at__lt=now,
    ).select_related("makerspace")
    for op in Op.objects.filter(pk__in=closed.values("owner_id")).select_related("makerspace", "confirmed_by")[:10]:
        with keep_going("backup.space_restore_gate", closed_is_failure=True, restore_id=str(op.pk)):
            try:
                recover_expired(op.makerspace, op.confirmed_by, now=now)
            except SourceMigrationRecoveryError as exc:
                logger.warning("space_restore_gate_not_reopened",
                               extra={"restore_id": str(op.pk), "error_code": exc.code})


def _dispatch(task, op):
    try:
        task.delay(str(op.pk))
    except Exception:
        # The resume sweep runs it on its next tick.
        logger.warning("space_restore_dispatch_failed", extra={"restore_id": str(op.pk)})


def dispatch_preview(op):
    _dispatch(run_space_restore_preview_task, op)


def dispatch_apply(op):
    _dispatch(run_space_restore_apply_task, op)
