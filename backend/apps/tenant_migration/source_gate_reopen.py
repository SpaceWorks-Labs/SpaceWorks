"""An operator ends the pause a move left on its source space (decision 2269).

Only a pause nobody uses any more may end: its lease has run out, or the run that owns it has
finished. An export, a restore or a cutover that still works holds the space's exclusive lock, and
a live run without the lock is recognised by its own record. It never happens by itself, because a
finished export keeps its pause on purpose until the switch-over. Ending it changes the fencing
token, so no archive made before can retire this space (``cutover_authority``).
"""

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.backup.models import MakerspaceRestoreOperation
from apps.data_export import storage
from apps.data_export.models import DataExportJob

from .gate_errors import SourceMigrationOwnershipError, SourceMigrationRecoveryError
from .gate_locks import try_acquire_exclusive
from .models_selfhost_move import SelfHostMoveRequest
from .models_source_gate import SourceMigrationGate
from .models_tenant_dump import TenantDumpCapture
from .source_gate import _gate_for_update, _open

State = SourceMigrationGate.State
RUNNING_EXPORT = (DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING)


def pause_status(makerspace, *, now=None):
    """What a screen shows: ``open``, ``paused`` or ``migrated_out``, and whether it can end now."""
    now = now or timezone.now()
    gate = SourceMigrationGate.objects.filter(makerspace=makerspace).first()
    if gate is None or gate.state == State.OPEN:
        return {"state": "open", "can_reopen": False, "reason": "",
                "lease_expires_at": None, "fencing_token": gate.fencing_token if gate else 0}
    reason = _in_use(gate, now)
    return {
        "state": "migrated_out" if gate.state == State.MIGRATED_OUT else "paused",
        "can_reopen": not reason, "reason": reason,
        "lease_expires_at": gate.lease_expires_at, "fencing_token": gate.fencing_token,
    }


@transaction.atomic
def end_pause(makerspace, actor, *, fencing_token, now=None):
    """Let people change the space again. ``fencing_token`` is the pause the operator was shown."""
    now = now or timezone.now()
    if not try_acquire_exclusive(makerspace.pk):
        raise SourceMigrationRecoveryError(REFUSALS["running"]())
    gate = _gate_for_update(makerspace.pk).first()
    if gate is None or gate.state == State.OPEN:
        raise SourceMigrationRecoveryError(gettext("This space is already open for changes."))
    reason = _in_use(gate, now)
    if reason:
        raise SourceMigrationRecoveryError(REFUSALS[reason]())
    if gate.fencing_token != fencing_token:
        raise SourceMigrationOwnershipError(gettext(
            "This space was paused again since you opened this page. Reload it and look again."))
    return _open(gate, actor, action="tenant_migration.source_pause_ended")


REFUSALS = {
    "migrated_out": lambda: gettext("This space has moved to another server. Undo the move instead."),
    "running": lambda: gettext(
        "An export, a restore or the switch-over is still working on this space. Wait until it has finished."),
    "held": lambda: gettext("The pause has not run out yet. Try again after the time shown."),
}


def _in_use(gate, now):
    """Why this pause may not end: ``migrated_out``, ``running``, ``held``, or nothing."""
    if gate.state == State.MIGRATED_OUT:
        return "migrated_out"
    expired = gate.lease_expires_at is None or gate.lease_expires_at <= now
    # A restore that stopped is ended by its own sweep, which also records how it failed.
    restore = MakerspaceRestoreOperation.objects.filter(pk=gate.owner_id, makerspace_id=gate.pk).first()
    if restore is not None:
        return "running" if restore.stage == restore.Stage.APPLYING else ""
    export = DataExportJob.objects.select_related("makerspace").filter(
        pk=gate.owner_id, makerspace_id=gate.pk).first()
    if export is not None:
        running = export.status in RUNNING_EXPORT and storage.job_deadline(export) > now
        return "running" if running else ""
    move = SelfHostMoveRequest.objects.filter(makerspace_id=gate.pk, export_attempt=gate.owner_id).first()
    if move is not None and move.status != SelfHostMoveRequest.Status.EXPORTING:
        return ""
    if expired:
        return ""
    capture = TenantDumpCapture.objects.filter(pk=gate.owner_id, makerspace_id=gate.pk).exists()
    return "running" if move is not None or capture else "held"
