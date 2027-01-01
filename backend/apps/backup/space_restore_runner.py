"""The two heavy steps of a per-space restore, run by Celery.

Preview opens the archive, computes the read-only preview and stores it with the live
fingerprint. Apply takes a mandatory safety backup of the live space first (Q16; a
failed safety backup refuses the restore), closes the space's source gate, re-checks the
fingerprint and runs ``apply_space_restore`` in ONE transaction. It reopens the gate,
then restores object bytes, audits and notifies (Q15). The deployment must be NORMAL.
"""

import logging

from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.translation import gettext

from .lost_files import MOSTLY_GONE, files_missing
from .models import BackupArchive, DeploymentRecoveryState, MakerspaceRestoreOperation as Op
from .space_restore_checks import loan_links_refused
from .space_restore_damage import damaged_files, require_accepted, require_still_there
from .space_restore_plan import SpaceRestoreError
from .space_restore_sealing import spare_key
from apps.core.lock_order import lock_makerspace
from apps.encryption.crypto import PiiError
from apps.audit import services as audit
from apps.space_controls.write_policy import SUSPENDED, permitted

from .space_restore_services import fail, transition

logger = logging.getLogger(__name__)


@permitted({SUSPENDED})
def run_preview(op_id):
    op = transition(op_id, (Op.Stage.REQUESTED,), Op.Stage.STAGING, progress={"step": "preview", "percent": 10})
    if op is None:
        return None
    from .space_restore_preview import compute_preview, live_fingerprint
    from .space_restore_staging import opened_space_archive
    try:
        with opened_space_archive(op.archive, op.makerspace) as archive:
            preview = compute_preview(op.makerspace, archive)
            fingerprint = live_fingerprint(op.makerspace)
    except Exception as exc:
        logger.exception("space_restore_preview_failed", extra={"restore_id": str(op_id)})
        return fail(op_id, (Op.Stage.STAGING,), _typed(exc))
    op = transition(op_id, (Op.Stage.STAGING,), Op.Stage.PREVIEW_READY, preview=preview,
                    preview_fingerprint=fingerprint, preview_ready_at=timezone.now(),
                    progress={"step": "preview_ready", "percent": 20})
    if op is not None:
        audit.record(op.requested_by, "backup.space_restore_preview_ready", makerspace=op.makerspace, target=op,
                     meta={"restore_id": str(op.pk), "removed_rows": preview["totals"]["removed_rows"],
                           "added_rows": preview["totals"]["added_rows"],
                           "blocking_count": preview["blocking_count"],
                           "money_after_restore_point": len(preview["money_after_restore_point"])})
    return op


@permitted({SUSPENDED})
def run_apply(op_id):
    op = Op.objects.select_related("makerspace", "archive").get(pk=op_id)
    claimed = Op.objects.filter(pk=op_id, stage=Op.Stage.APPLYING, applied_at__isnull=True).update(
        applied_at=timezone.now(),
    )
    if not claimed:
        op.refresh_from_db()
        return op
    op.refresh_from_db()
    try:
        if op.report.get("objects_pending"):
            report = _retry_object_copy(op)
        else:
            safety = _safety_backup(op)
            _progress(op_id, "restoring", 50, safety_archive=safety)
            op.safety_archive = safety
            report = _apply_and_restore_objects(op)
    except Exception as exc:
        logger.exception("space_restore_apply_failed", extra={"restore_id": str(op_id)})
        op.refresh_from_db(fields=("report",))
        error = objects_incomplete() if op.report.get("objects_pending") else _typed(exc)
        return fail(op_id, (Op.Stage.APPLYING,), error, actor=op.confirmed_by)
    report.pop("objects_pending", None)
    done = transition(op_id, (Op.Stage.APPLYING,), Op.Stage.COMPLETED, report=report,
                      finished_at=timezone.now(), progress={"step": "completed", "percent": 100})
    if done is not None:
        audit.record(done.confirmed_by, "backup.space_restore_completed", makerspace=done.makerspace,
                     target=done, meta={
                         "restore_id": str(done.pk), "archive_id": str(done.archive_id),
                         "safety_archive_id": str(done.safety_archive_id),
                         "removed_rows": sum(report["removed"].values()),
                         "restored_rows": sum(report["restored"].values()),
                         "money_after_restore_point": len(report["money_after_restore_point"]),
                         "objects_restored": report.get("objects_restored", 0),
                         "files_missing": report.get("files_missing", 0),
                         "safety_backup_lacks": report.get("safety_backup_lacks", 0)})
        from .space_restore_notifications import notify_outcome
        notify_outcome(done)
    return done


def _files_to_go_without(op, archive):
    """(files the copy skips, number of files that will be missing), never more than was accepted."""
    from .space_restore_apply import restore_order
    from .space_restore_plan import SpaceArchive
    from .space_restore_skips import planned_skips

    view = SpaceArchive(archive.root)  # its own reading: apply plans the opened one itself
    found = damaged_files(op.makerspace, view, planned_skips(op.makerspace, view, restore_order(view)))
    require_accepted(found, (op.preview.get("damaged_files") or {}).get("missing", []))
    return found["tolerated"], found["count"]


def _safety_backup(op):
    """A fresh archive of the live space; the restore refuses if it does not complete."""
    from .services import create_archive, run_archive
    archive = create_archive(op.confirmed_by, scope=BackupArchive.Scope.MAKERSPACE,
                             makerspace=op.makerspace, trigger=BackupArchive.Trigger.SAFETY)
    _progress(op.pk, "safety_backup", 30, safety_archive=archive)
    result = run_archive(archive.pk)
    if result is not None and result.failure_detail == MOSTLY_GONE:
        raise SpaceRestoreError("safety_backup_failed", gettext(MOSTLY_GONE))
    if result is None or result.status != BackupArchive.Status.AVAILABLE:
        raise SpaceRestoreError("safety_backup_failed", "The safety backup of the live space did not complete.")
    return result


def _lacking(safety):
    """How many files the safety backup does not hold because the store no longer had them."""
    return files_missing(safety.manifest) + len(safety.manifest.get("storage", {}).get("missing_pictures", ()))


def _apply_and_restore_objects(op):
    """ONE transaction inside the closed source gate, then the bytes after it commits."""
    from apps.tenant_migration.source_gate import quiesced_snapshot
    from .space_restore_apply import apply_space_restore
    from .space_restore_objects import named_files, referenced_keys, restore_objects
    from .space_restore_leftovers import as_list, delete_files_of_removed_rows
    from .space_restore_payment_notice import account_before, tell_after_restore
    from .space_restore_pictures import follow_account_pictures
    from .space_restore_plan import MONEY_LABELS
    from .space_restore_preview import live_fingerprint, rows_after_restore_point
    from .space_restore_staging import opened_space_archive

    space = op.makerspace
    owner_id = op.pk  # so the resume sweep can tell this restore's gate if the worker dies
    leases = []
    with opened_space_archive(op.archive, space) as archive:
        tolerated, missing = _files_to_go_without(op, archive)  # hashed before the space is closed
        spare = spare_key(space.pk)  # the key service is asked before the space is closed
        try:
            with quiesced_snapshot(space, op.confirmed_by, owner_id=owner_id, on_claim=leases.append):
                state = DeploymentRecoveryState.load()
                if state.mode != DeploymentRecoveryState.Mode.NORMAL or state.active_restore_id:
                    raise SpaceRestoreError("deployment_busy", "A whole-platform restore or quiescence is active.")
                locked = lock_makerspace(space.pk, role="lock_only")
                if live_fingerprint(locked) != op.preview_fingerprint:
                    raise SpaceRestoreError("live_drift", "The space changed after the preview; preview it again.")
                money = rows_after_restore_point(locked, MONEY_LABELS, op.snapshot_at)
                wanted, resting = named_files(space.pk)
                files_before = wanted | resting
                payment_account = account_before(locked)
                require_still_there(archive, tolerated)
                report = apply_space_restore(locked, archive, spare=spare)
                report["files_missing"] = missing
                report["files_left_alone"] = tolerated  # the retry of the file copy skips the same ones (F43)
                report["safety_backup_lacks"] = _lacking(op.safety_archive)
                from apps.data_export.loan_context_integrity import validate_loan_context_import
                try:
                    validate_loan_context_import(locked.pk)
                except ValueError:
                    raise loan_links_refused() from None
                from apps.makerspaces.loan_context_generations import rotate
                rotate(locked)
                from .station_revocation import revoke_station_credentials
                report["station_credentials_revoked"] = revoke_station_credentials(
                    makerspace=locked, actor=op.confirmed_by)
                report.update(money_after_restore_point=money, rows_restored=True, objects_pending=True)
                # Saved with the rows: a retry after a failed file copy must know them too (aud-security r6 R2).
                op.files_to_delete = as_list(files_before - referenced_keys(space.pk))
                if not _progress(op.pk, "objects", 80, report=report, files_to_delete=op.files_to_delete):
                    raise SpaceRestoreError("stage_conflict", gettext("The restore is no longer applying."))
        finally:
            for lease in leases:
                _reopen_own_gate(space, lease, op.confirmed_by)
        tell_after_restore(payment_account, space, op.confirmed_by)  # the gate is open again
        report["account_pictures_followed"] = follow_account_pictures(space.pk)
        restored = restore_objects(archive, op.pk, allowed_keys=referenced_keys(space.pk), tolerated=tolerated)
        report.update(delete_files_of_removed_rows(op, restored.pop("archived")), **restored)
    return report


@transaction.atomic
def _reopen_own_gate(space, lease, actor):
    """Owner and token are proven under the gate's own lock, so a newer freeze stays closed."""
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from apps.tenant_migration.source_gate import acquire_exclusive, reopen_after_verified_abort

    acquire_exclusive(space.pk)
    if SourceMigrationGate.objects.filter(makerspace=space, owner_id=lease.owner_id,
                                          fencing_token=lease.fencing_token).exists():
        reopen_after_verified_abort(space, actor)


def objects_incomplete():
    return SpaceRestoreError("objects_incomplete", gettext(
        "The database rows were restored, but stored files may be incomplete. "
        "Ask the platform operator to retry the file restore."
    ))


@permitted({SUSPENDED})
def retry_space_objects(op_id):
    op = Op.objects.select_related("archive", "makerspace").get(pk=op_id)
    if not op.applied_at or op.stage != Op.Stage.FAILED or op.error_code != "objects_incomplete":
        raise SpaceRestoreError("stage_conflict", gettext("This restore has no incomplete file copy to retry."))
    try:
        with transaction.atomic():
            lock_makerspace(op.makerspace_id, role="lock_only")
            if Op.objects.filter(makerspace=op.makerspace, applied_at__gt=op.applied_at).exists():
                raise SpaceRestoreError("newer_restore", gettext("A newer restore has already started for this makerspace."))
            moved = Op.objects.filter(pk=op.pk, stage=Op.Stage.FAILED, error_code="objects_incomplete",
                                      report__objects_pending=True).update(
                stage=Op.Stage.APPLYING, applied_at=None, finished_at=None, error_code="", error_detail="",
                progress={"step": "objects", "percent": 80}, updated_at=timezone.now(),
            )
            if not moved:
                raise SpaceRestoreError("stage_conflict", gettext("This restore has no incomplete file copy to retry."))
            audit.record(None, "backup.space_restore_objects_retried", makerspace=op.makerspace, target=op)
    except IntegrityError:
        raise SpaceRestoreError("restore_in_progress", gettext("Another restore is in progress.")) from None
    return run_apply(op.pk)


def _retry_object_copy(op):
    from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
    from .space_restore_leftovers import delete_files_of_removed_rows
    from .space_restore_objects import referenced_keys, restore_objects
    from .space_restore_pictures import follow_account_pictures
    from .space_restore_staging import opened_space_archive

    with http_boundary_tenant_write(op.makerspace_id):
        state = DeploymentRecoveryState.load()
        if state.mode != DeploymentRecoveryState.Mode.NORMAL or state.active_restore_id:
            raise SpaceRestoreError("deployment_busy", gettext("A whole-platform restore or quiescence is active."))
        with opened_space_archive(op.archive, op.makerspace) as archive:
            follow_account_pictures(op.makerspace_id)
            restored = restore_objects(archive, op.pk, allowed_keys=referenced_keys(op.makerspace_id),
                                       tolerated=op.report.get("files_left_alone", ()))
        deleted = delete_files_of_removed_rows(op, restored.pop("archived"))
    return {**op.report, **restored, **deleted}


def _progress(op_id, step, percent, **fields):
    return Op.objects.filter(pk=op_id, stage=Op.Stage.APPLYING).update(
        progress={"step": step, "percent": percent}, **fields,
    )


def _typed(exc):
    """What the superadmin reads. An unknown error is named by its type: its own text can hold personal data."""
    if isinstance(exc, SpaceRestoreError):
        return exc
    if isinstance(exc, PiiError):
        return SpaceRestoreError("encryption_unavailable", gettext(
            "This server could not use its encryption keys for this backup. Check PII_MASTER_KEY and "
            "PII_SEARCH_HASH_KEY and restore again. Nothing was changed."
        ))
    return SpaceRestoreError("restore_failed", gettext(
        "The restore stopped because of an unexpected error (%(error)s). The server log has the details. "
        "Nothing was changed."
    ) % {"error": type(exc).__name__})
