"""Hold ONE space still while it is copied, where the file storage keeps no versions (aud-security r3 R2).

Without versions a copy needs files that do not change under it, and an upload address that a browser already holds
cannot be taken back. So the space's own source gate is closed first (its reads and every other space go on), the
addresses run out, the space is copied and the gate opens again. Spaces copied one after the other are closed together
and share that one wait. The caller holds the deployment operation lock, so a gate that this module closed and that
nobody is copying under that lock belongs to a worker that died (``reopen_abandoned``).
"""

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.backup.services_lease import lease_is_live
from apps.backup.build_errors import BackupBuildError
from apps.backup.models import DeploymentRecoveryState
from apps.backup.operation_lock import OperationLockUnavailable, deployment_operation_lock
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)
#: The gates `together` closed and that are still to be copied: makerspace id -> lease.
_waiting = ContextVar("spaces_closed_for_backup", default=None)


def needed():
    """Whether a copy on this server has to stop changes first; None when the file storage cannot say."""
    from apps.backup.archive_payload import _storage_modes

    try:
        return "quiesced" in _storage_modes().values()
    except Exception:
        logger.warning("backup_storage_mode_unknown", exc_info=True)
        return None


@contextmanager
def together(archives):
    """Close the spaces of these archives, wait once, and let each `copying` reopen its own."""
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed

    _require_normal()
    if lease_is_live():  # a killed worker's: every build would be refused, so nobody's changes are stopped for it
        raise OperationLockUnavailable("Another backup already holds the deployment lease.")
    waiting = {}
    token = _waiting.set(waiting)
    try:
        for archive in archives:
            with keep_going("backup.close_space", makerspace_id=archive.makerspace_id):
                try:
                    waiting[archive.makerspace_id] = _close(archive)
                except SourceMigrationGateClosed:
                    # A move or a restore holds this space. Its own copy reports that; the others go on.
                    logger.info("backup_space_already_closed", extra={"makerspace_id": archive.makerspace_id})
        _settle(list(waiting.values()), drop=lambda lease: _reopen(waiting.pop(lease.makerspace_id)))
        yield
    finally:
        _waiting.reset(token)
        for lease in waiting.values():
            _reopen(lease)


@contextmanager
def copying(archive):
    """Keep this archive's space closed for the copy, then reopen it whatever happened."""
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    from apps.tenant_migration.source_gate_quiesce import renew_closed

    lease = (_waiting.get() or {}).pop(archive.makerspace_id, None)
    fresh = lease is None
    if fresh:
        _require_normal()
        try:
            lease = _close(archive)
        except SourceMigrationGateClosed as exc:
            raise BackupBuildError("Another move, export or restore is working on this space.") from exc
    try:
        if fresh:
            _settle([lease])
        else:
            renew_closed(lease)
        _renew_waiting()
        yield
    finally:
        _reopen(lease)


def _renew_waiting():
    """The spaces closed together that are still to be copied keep their lease while this one is copied."""
    from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError
    from apps.tenant_migration.source_gate_quiesce import renew_closed

    for lease in (_waiting.get() or {}).values():
        try:
            renew_closed(lease)
        except SourceMigrationOwnershipError:  # its own copy reports that; this one goes on
            logger.warning("backup_space_no_longer_closed", extra={"makerspace_id": lease.makerspace_id})


def reopen_abandoned():
    """Reopen the spaces a killed backup left closed. The caller holds the deployment operation lock."""
    from apps.operations.sweep_isolation import keep_going
    from apps.tenant_migration.source_gate import _lease

    if _waiting.get() is not None:
        return  # this run's own spaces are closed on purpose
    for gate in _closed_gates():  # one that cannot be reopened never keeps the other spaces closed
        with keep_going("backup.abandoned_pause", closed_is_failure=True, makerspace_id=gate.makerspace_id):
            _release_dead(_lease(gate))


def reopen_abandoned_when_idle():
    """The same from the periodic sweep, which starts without the lock."""
    if not _closed_gates().exists():
        return
    try:
        with deployment_operation_lock():
            reopen_abandoned()
    except OperationLockUnavailable:
        return  # a backup is running; its own spaces are closed on purpose


def _closed_gates():
    from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate

    return Gate.objects.filter(purpose=Gate.Purpose.BACKUP, state__in=(Gate.State.DRAINING, Gate.State.QUIESCED))


def _require_normal():
    state = DeploymentRecoveryState.load()
    if state.mode != DeploymentRecoveryState.Mode.NORMAL or state.active_restore_id:
        raise BackupBuildError("The deployment is already quiesced or quarantined.")


def _close(archive):
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from apps.tenant_migration.source_gate import claim

    return claim(archive.makerspace, archive.requested_by, owner_id=archive.pk,
                 purpose=SourceMigrationGate.Purpose.BACKUP)


def _settle(leases, drop=None):
    """Wait until the last upload address of all these spaces has ended, then mark each one still."""
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from apps.tenant_migration.source_gate_quiesce import mark_quiesced

    if not leases:
        return
    ends = SourceMigrationGate.objects.filter(
        makerspace_id__in=[lease.makerspace_id for lease in leases]).values_list("presign_drain_until", flat=True)
    left = max((end - timezone.now()).total_seconds() for end in ends if end is not None)
    _wait(max(0, left, int(settings.BACKUP_PRESIGN_DRAIN_SECONDS)))
    for lease in leases:
        try:
            mark_quiesced(lease)
        except Exception as exc:
            if drop is None:
                raise
            # One space that cannot be held still is let go; the others are still copied.
            note_failure("backup.still_space", exc)
            logger.warning("backup_space_not_still", extra={"makerspace_id": lease.makerspace_id})
            drop(lease)


def _wait(seconds):
    if seconds:
        time.sleep(seconds)


def _reopen(lease):
    from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError
    from apps.tenant_migration.source_gate_release import release_after_copy_capture

    try:
        release_after_copy_capture(lease)
    except SourceMigrationOwnershipError:
        _release_dead(lease)  # still draining, or the lease ran out during a long copy


def _release_dead(lease):
    from apps.tenant_migration.gate_locks import acquire_exclusive
    from apps.tenant_migration.source_gate_release import release_failed_run

    with transaction.atomic():
        acquire_exclusive(lease.makerspace_id)
        release_failed_run(lease)
