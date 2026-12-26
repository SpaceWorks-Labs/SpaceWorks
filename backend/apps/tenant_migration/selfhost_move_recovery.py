"""Release a self-host move whose export worker died before recording an outcome.

``start_export`` moves a request to EXPORTING and hands one attempt to the worker. If that
worker is killed, the task is lost or the database errors before ``_finish`` commits, the
request would hold the space's single open-move slot for ever. The artifact sweep fails such
an export whose worker is silent (``selfhost_move_heartbeat``; a move still queued waits the
source-gate lease), never one whose worker still holds the space, so the superadmin can run it
again; a late finish of the old attempt is fenced by ``export_attempt``.
The same transaction ends the space's write freeze when that attempt still owns it.
The swept attempt's output file (partial or complete) is removed after commit: no ``artifact_path``
names it, so neither the retention sweep nor the tenant purge would ever find it.
"""
from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit
from apps.core.lock_order import lock_makerspace_rows
from apps.operations.sweep_isolation import keep_going

from .gate_locks import try_acquire_exclusive
from .models_selfhost_move import SelfHostMoveRequest
from .selfhost_move import export_output_path
from .selfhost_move_heartbeat import interrupted
from .source_gate_sweep import release_run_of

Status = SelfHostMoveRequest.Status
INTERRUPTED = "export_interrupted"


def fail_interrupted_selfhost_move_exports(*, now=None):
    stuck = SelfHostMoveRequest.objects.filter(
        interrupted(now or timezone.now(), settings.TENANT_MIGRATION_GATE_LEASE_SECONDS))
    failed = []
    for move_id, space_id in stuck.order_by("pk").values_list("pk", "makerspace_id").iterator(chunk_size=100):
        with keep_going("selfhost_move_recovery", move_id=move_id), transaction.atomic():
            # Held means the worker is still reading the space: it ends its own freeze when it stops.
            if not try_acquire_exclusive(space_id):
                continue
            if lock_makerspace_rows((space_id,), role="lock_only").first() is None:
                continue
            move = stuck.select_for_update(of=("self",)).select_related("makerspace").filter(pk=move_id).first()
            if move is None:
                continue
            move.status, move.failure_code, move.exported_at = Status.FAILED, INTERRUPTED, None
            move.save(update_fields=["status", "failure_code", "exported_at", "updated_at"])
            output = export_output_path(move.pk, move.export_attempt)
            transaction.on_commit(lambda output=output: output.unlink(missing_ok=True))
            audit.record(None, "selfhost_move.export_failed", makerspace=move.makerspace, target=move,
                         meta={"status": move.status, "failure_code": move.failure_code})
            release_run_of(space_id, move.export_attempt)
            failed.append(move)
    from .selfhost_move_notifications import notify_status
    for move in failed:
        with keep_going("selfhost_move_notice", move_id=move.pk):
            notify_status(move)
    return len(failed)
