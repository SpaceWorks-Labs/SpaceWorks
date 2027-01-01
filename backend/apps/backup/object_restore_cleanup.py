"""Cleanup of rollback bytes after a restore has reached a terminal stage."""

import logging
from contextlib import nullcontext

from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows
from apps.core.makerspace_admission import archived_write_authority, retain_admission
from apps.operations.cloud_jobs import bounded
from apps.operations.models_cloud_jobs import CloudTaskState
from apps.operations.sweep_isolation import keep_going
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
from apps.tenant_migration.gate_locks import SOURCE_GATE_LOCK_NAMESPACE
from apps.tenant_migration.gate_runtime import has_tenant_lock_key

from .models import DeploymentRecoveryState, RestoreOperation, RestoreRollbackObject
from .operation_lock import OperationLockUnavailable, deployment_operation_lock

logger = logging.getLogger(__name__)
TERMINAL = (RestoreOperation.Stage.COMPLETED, RestoreOperation.Stage.RESTORED_QUARANTINED)
RESTORE_CLEANUP_STAGES = (*TERMINAL, RestoreOperation.Stage.FAILED, RestoreOperation.Stage.ABORTED)
HOST_CURSOR_KEY = "backup.rollback_cleanup.host"


def cleanup_expired_rollback_objects(limit=100):
    if type(limit) is not int or not 1 <= limit <= 1000:
        raise ValueError("Rollback cleanup limit is outside supported bounds.")
    acquired = False
    try:
        with deployment_operation_lock(blocking=False) as guard:
            acquired = True
            candidates = RestoreRollbackObject.objects.filter(
                expires_at__lte=timezone.now(), restore__stage__in=RESTORE_CLEANUP_STAGES,
            )
            if bounded.active():
                return _clean(candidates, limit=limit, guard=guard, scheduled=True)
            return _clean_host_page(candidates, limit=limit, guard=guard)
    except OperationLockUnavailable:
        if acquired:
            raise
        return 0


def cleanup_rollback_objects(restore):
    """Host entry point. The supervisor already owns the deployment operation lock."""
    return _clean(RestoreRollbackObject.objects.filter(restore_id=restore.pk),
                  limit=None, guard=None, scheduled=False)


def _check(guard):
    if hasattr(guard, "assert_valid"):
        guard.assert_valid()


def _clean_host_page(candidates, *, limit, guard):
    """Bound attempts under the deployment lock, including unavailable rows."""
    _check(guard)
    if not DeploymentRecoveryState.objects.filter(pk=1, mode=DeploymentRecoveryState.Mode.NORMAL).exists():
        return 0
    # Nothing to clean and no cursor yet: an idle installation writes nothing.
    if not CloudTaskState.objects.filter(key=HOST_CURSOR_KEY).exists() and not candidates.exists():
        return 0
    state, _ = CloudTaskState.objects.get_or_create(key=HOST_CURSOR_KEY)
    after = state.checkpoint.get("after_pk", 0)
    rows = list(candidates.filter(pk__gt=after).order_by("pk").values_list("pk", "makerspace_id")[:limit])
    cleaned = 0
    for index, (object_id, makerspace_id) in enumerate(rows):
        # A blocked row retains its locator and quota. Visit it again after wrapping.
        checkpoint = ({} if index == len(rows) - 1 and len(rows) < limit else {"after_pk": object_id})
        state.checkpoint = checkpoint
        passed = False
        with keep_going("backup.rollback_cleanup", rollback_object_id=object_id):
            with transaction.atomic():
                _check(guard)
                done = _clean_row(object_id, makerspace_id, guard=guard, scheduled=True)
                _check(guard)
                state.save(update_fields=["checkpoint"])
            passed = True
        if passed:
            cleaned += done
        else:  # its own rollback took the step back: a row that always fails must not stop every later run
            _check(guard)
            state.save(update_fields=["checkpoint"])
    if not rows and after:
        _check(guard)
        state.checkpoint = {}
        state.save(update_fields=["checkpoint"])
    return cleaned


def _clean(candidates, *, limit, guard, scheduled):
    cleaned = 0
    candidates = candidates.order_by("pk").only("id", "makerspace")
    rows = (bounded.page(candidates, "rollback-objects") if bounded.active()
            else candidates.iterator(chunk_size=limit or 100))
    for row in rows:
        _check(guard)
        done = False
        # A restore by hand must hear about a file it could not remove; the periodic run goes on with the next one.
        with keep_going("backup.rollback_cleanup_chunk", rollback_object_id=row.pk) if scheduled else nullcontext():
            done = _clean_row(row.pk, row.makerspace_id, guard=guard, scheduled=scheduled)
        if done:
            cleaned += 1
            if cleaned == limit:
                break
    return cleaned


@transaction.atomic
def _clean_row(object_id, makerspace_id, *, guard, scheduled):
    space = None
    if makerspace_id is not None:
        if not has_tenant_lock_key(makerspace_id):
            return False
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_xact_lock_shared(%s, %s)",
                           [SOURCE_GATE_LOCK_NAMESPACE, makerspace_id])
            if not cursor.fetchone()[0]:
                return False
        try:
            space = lock_makerspace_rows((makerspace_id,), role="write", no_key=True,
                                         archived_cleanup=(makerspace_id,)).get()
        except (SourceMigrationGateClosed, NotFound):
            return False
    row = RestoreRollbackObject.objects.select_for_update().filter(
        pk=object_id, makerspace_id=makerspace_id,
    ).first()
    if row is None or (scheduled and row.expires_at > timezone.now()):
        return False
    restore = RestoreOperation.objects.select_for_update().get(pk=row.restore_id)
    recovery = DeploymentRecoveryState.objects.select_for_update().filter(pk=1).first()
    if restore.stage not in RESTORE_CLEANUP_STAGES or recovery is None:
        return False
    if recovery.mode != DeploymentRecoveryState.Mode.NORMAL and not (
        not scheduled and recovery.mode == DeploymentRecoveryState.Mode.QUARANTINED
        and recovery.active_restore_id == restore.pk and restore.stage == RestoreOperation.Stage.RESTORED_QUARANTINED
    ):
        return False
    if RestoreOperation.objects.exclude(stage__in=RESTORE_CLEANUP_STAGES).exists():
        return False

    if space is None:
        authority = nullcontext()
    elif space.archived_at is not None:
        authority = archived_write_authority(space, "archived_cleanup")
    else:
        authority = retain_admission((space.pk,))
    with authority:
        return _delete_locked(row, restore, space, guard=guard, scheduled=scheduled)


def _delete_locked(row, restore, space, *, guard, scheduled):
    from . import object_restore, storage
    from apps.makerspaces import limits

    _check(guard)
    client = None
    try:
        if row.copy_key:
            client = storage.client()
            object_restore.delete_all_versions(client, bucket=object_restore._bucket(row.bucket_kind), key=row.copy_key)
        elif row.source_version_id and restore.stage in TERMINAL:
            client = storage.client()
            client.delete_object(Bucket=object_restore._bucket(row.bucket_kind), Key=row.source_key,
                                 VersionId=row.source_version_id)
    except Exception:
        logger.warning("rollback_object_cleanup_failed",
                       extra={"error_code": "storage_unavailable", "rollback_object_id": row.pk})
        if not scheduled:
            raise
        return False
    finally:
        if client is not None and hasattr(client, "close"):
            client.close()
    _check(guard)
    if space is not None and row.size_bytes:
        limits.free_storage(space, row.size_bytes)
    audit.record(None, "backup.rollback_object_pruned", makerspace=space, target=row,
                 meta={"restore_id": str(restore.pk), "size_bytes": row.size_bytes})
    row.delete()
    return True
