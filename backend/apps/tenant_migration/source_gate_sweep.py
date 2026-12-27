"""End a source freeze whose worker died before it could record its own failure.

A run that fails ends its freeze itself, in the step that records the failure. A killed worker
records nothing, so the artifact sweep looks behind every closed gate for the run that owns it:
a console export's job, a self-host move's attempt or a dump capture, all of which use their own
id as the gate owner. A live run holds the space's exclusive lock and is skipped. A finished
export keeps its freeze for cutover, and a freeze with no known run (the command line) is left
for the operator's ``recover_source_migration_gate``. A space restore also owns its gate by its
own id, but the restore sweep (``apps.backup.tasks_space_restore``) reopens that one, once the
lease has run out.
"""

import logging

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext

from apps.data_export import services as export_services, storage
from apps.data_export.models import DataExportJob

from .export_failure import tell_export_failed
from .gate_locks import try_acquire_exclusive
from .models_selfhost_move import SelfHostMoveRequest
from .models_source_gate import SourceMigrationGate
from .models_tenant_dump import TenantDumpCapture
from .source_gate import _lease
from .source_gate_release import record_after_release, release_failed_run
from apps.operations.sweep_isolation import note_failure

State = SourceMigrationGate.State
logger = logging.getLogger(__name__)


def release_interrupted_freezes(*, now=None):
    now = now or timezone.now()
    released = 0
    closed = SourceMigrationGate.objects.filter(state__in=(State.DRAINING, State.QUIESCED))
    for space_id in list(closed.order_by("pk").values_list("pk", flat=True)):
        ended = None
        try:
            with transaction.atomic():
                if not try_acquire_exclusive(space_id):
                    continue
                gate = closed.filter(pk=space_id).first()
                record = None if gate is None else _record_of_ended_run(gate, now)
                if record is not None and release_failed_run(_lease(gate)):
                    record_after_release(record, space_id)  # after: a frozen space refuses the write
                    released += 1
                    ended = gate.owner_id
        except Exception as exc:  # one space must not keep every later one frozen; the next sweep tries it again
            note_failure("tenant_migration.release_interrupted_freezes", exc)
            logger.exception("tenant_migration.freeze_release_failed", extra={"makerspace_id": space_id})
        if ended is not None:
            tell_export_failed(ended)  # outside the transaction: mail is slow
    return released


def hold_freeze_of(makerspace_id, owner_id):
    """Take the lock ``release_run_of`` needs, if this run still freezes the space. False: it is still at work."""
    frozen = owner_id is not None and SourceMigrationGate.objects.filter(pk=makerspace_id, owner_id=owner_id).exists()
    return not frozen or try_acquire_exclusive(makerspace_id)


def release_run_of(makerspace_id, owner_id):
    """Release the freeze this run owns, if any. The caller holds the exclusive lock."""
    gate = SourceMigrationGate.objects.filter(pk=makerspace_id, owner_id=owner_id).first()
    return gate is not None and owner_id is not None and release_failed_run(_lease(gate))


def _record_of_ended_run(gate, now):
    """``None`` while the owning run can still finish, else what records a run found dead here."""
    job = DataExportJob.objects.select_related("makerspace", "requested_by").filter(
        pk=gate.owner_id, makerspace_id=gate.pk).first()
    if job is not None:
        if job.status == DataExportJob.Status.RUNNING and storage.job_deadline(job) <= now:
            return lambda: export_services._fail_job(
                job, DataExportJob.FailureCode.DEADLINE_EXCEEDED,
                gettext("The export worker did not finish before its deadline."), delete_on_commit=True)
        return _nothing if job.status == DataExportJob.Status.FAILED else None
    capture = TenantDumpCapture.objects.filter(pk=gate.owner_id, makerspace_id=gate.pk).first()
    if capture is not None:
        if gate.lease_expires_at > now:  # its worker may still release it
            return _nothing if capture.status == TenantDumpCapture.Status.FAILED else None
        if capture.status == TenantDumpCapture.Status.CAPTURING:
            from .tenant_dump_capture import _fail_capture
            return lambda: _fail_capture(
                capture.pk, RuntimeError(gettext("The capture worker stopped before it finished.")))
        return _nothing
    failed_move = SelfHostMoveRequest.objects.filter(
        makerspace_id=gate.pk, export_attempt=gate.owner_id, status=SelfHostMoveRequest.Status.FAILED)
    return _nothing if failed_move.exists() else None


def _nothing():
    """The run already recorded its own end."""
