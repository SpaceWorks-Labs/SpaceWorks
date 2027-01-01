"""Per-space restore lifecycle: request -> preview -> confirm -> apply (superadmin only).

Every transition is a row-locked compare-and-set on the operation and writes an audit row
in the restored space. The heavy steps (preview, apply) run in Celery; these functions
only move the journal and dispatch. The views own re-authentication and the typed slug.
"""

from django.utils.translation import gettext
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.core.lock_order import lock_makerspaces
from apps.accounts.platform_authority import is_platform_superadmin
from apps.audit import services as audit
from apps.space_controls.write_policy import SUSPENDED, permitted
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write

from .models import BackupArchive, MakerspaceRestoreOperation as Op
from .space_restore_plan import SpaceRestoreError
from .space_restore_staging import require_restorable, require_server_identity

OPEN_FOR_ABORT = (Op.Stage.REQUESTED, Op.Stage.STAGING, Op.Stage.PREVIEW_READY)


def _require_superadmin(actor):
    if not is_platform_superadmin(actor):
        raise PermissionDenied(gettext("Only the platform superadmin restores a makerspace."))


@permitted({SUSPENDED})  # restoring is how the superadmin repairs a paused space; a move freeze still refuses
def request_restore(actor, makerspace, archive):
    _require_superadmin(actor)
    try:
        require_server_identity()
        # The request and its receipt are tenant rows: none is written into a space frozen for a move.
        with http_boundary_tenant_write(makerspace.pk), transaction.atomic():
            lock_makerspaces((makerspace.pk,), role="lock_only")
            archive = BackupArchive.objects.select_for_update().filter(pk=archive.pk).first()
            if archive is None:
                raise SpaceRestoreError("archive_unavailable", "This restore point is not available.")
            require_restorable(archive, makerspace)
            snapshot_at = parse_datetime(str(archive.manifest.get("snapshot_at") or "")) or archive.completed_at
            op = Op.objects.create(makerspace=makerspace, archive=archive, requested_by=actor,
                                   snapshot_at=snapshot_at)
            audit.record(actor, "backup.space_restore_requested", makerspace=makerspace, target=op,
                         meta={"restore_id": str(op.pk), "archive_id": str(archive.pk), "source": op.source})
    except SpaceRestoreError as exc:
        raise ValidationError({"detail": str(exc), "code": exc.code}) from None
    except IntegrityError:
        raise ValidationError({"detail": gettext("This makerspace already has a restore in progress."),
                               "code": "restore_in_progress"}) from None
    from .tasks_space_restore import dispatch_preview
    dispatch_preview(op)
    return op


@transaction.atomic
def transition(op_id, expected, stage, **fields):
    """Compare-and-set one stage change; returns the locked row or None if it moved."""
    from apps.core.lock_order import lock_audited_rows
    op = lock_audited_rows(Op.objects.filter(pk=op_id, stage__in=expected), role="lock_only").first()
    if op is None:
        return None
    op.stage = stage
    for name, value in fields.items():
        setattr(op, name, value)
    op.save()
    return op


@permitted({SUSPENDED})
def confirm_restore(actor, op, typed_slug, without_missing_files=False):
    _require_superadmin(actor)
    if typed_slug != op.makerspace.slug:
        raise ValidationError({"detail": gettext("Type the makerspace's slug exactly to confirm."), "code": "confirmation_mismatch"})
    missing = (op.preview.get("damaged_files") or {}).get("count", 0)
    if missing and not without_missing_files:
        raise ValidationError({"detail": gettext(
            "Tick \"Restore without these %(count)s files\" to restore without them, or choose another restore point."
        ) % {"count": missing}, "code": "missing_files_not_accepted"})
    if op.preview.get("blocked"):
        raise ValidationError({"detail": gettext("Rows outside this space would be left pointing at removed rows."),
                               "code": "dangling_references"})
    # The stage change and its audit row commit together, or neither does; a space frozen for a move refuses both.
    with http_boundary_tenant_write(op.makerspace_id), transaction.atomic():
        moved = transition(op.pk, (Op.Stage.PREVIEW_READY,), Op.Stage.APPLYING, confirmed_by=actor,
                           progress={"step": "queued", "percent": 0})
        if moved is None:
            raise ValidationError({"detail": gettext("This restore is not waiting for confirmation."),
                                   "code": "stage_conflict"})
        audit.record(actor, "backup.space_restore_confirmed", makerspace=moved.makerspace, target=moved,
                     meta={"restore_id": str(moved.pk), "archive_id": str(moved.archive_id),
                           "files_missing": missing})
    from .tasks_space_restore import dispatch_apply
    dispatch_apply(moved)
    return moved


@permitted({SUSPENDED})
def abort_restore(actor, op):
    _require_superadmin(actor)
    previous = op.stage
    with transaction.atomic():
        moved = transition(op.pk, OPEN_FOR_ABORT, Op.Stage.ABORTED, finished_at=timezone.now())
        if moved is None:
            raise ValidationError({"detail": gettext("Only a restore that has not started applying can be cancelled."),
                                   "code": "stage_conflict"})
        audit.record(actor, "backup.space_restore_aborted", makerspace=moved.makerspace, target=moved,
                     meta={"restore_id": str(moved.pk), "stage": previous})
    return moved


def fail(op_id, stage_from, error, actor=None):
    code = getattr(error, "code", "restore_failed")
    detail = str(error).strip()[:500] or "The restore failed."
    with transaction.atomic():
        moved = transition(op_id, stage_from, Op.Stage.FAILED, error_code=code, error_detail=detail,
                           finished_at=timezone.now())
        if moved is not None:
            audit.record(actor, "backup.space_restore_failed", makerspace=moved.makerspace, target=moved,
                         meta={"restore_id": str(moved.pk), "stage": stage_from[0], "error_code": code,
                               "rows_restored": bool(moved.report.get("rows_restored"))})
    if moved is not None:
        from .space_restore_notifications import notify_outcome
        notify_outcome(moved)
    return moved


def restore_points(makerspace):
    return BackupArchive.objects.filter(
        scope=BackupArchive.Scope.MAKERSPACE, makerspace=makerspace, status=BackupArchive.Status.AVAILABLE,
    ).order_by("-completed_at")
