"""Fenced releases of a source freeze: a completed copy capture, and any run that failed."""

import logging

from django.db import connection, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.audit import services as audit

from .gate_errors import SourceMigrationGateError, SourceMigrationOwnershipError
from .gate_locks import acquire_exclusive
from .models_source_gate import SourceMigrationGate
from .source_gate import _gate_for_update, _require_live_owner

logger = logging.getLogger(__name__)


def release_after_copy_capture(lease, *, actor=None):
    """Reopen only the live owner of a completed copy: a `copy_capture` or a one-space `backup`."""
    with transaction.atomic():
        acquire_exclusive(lease.makerspace_id)
        gate = _gate_for_update(lease.makerspace_id).get()
        _require_live_owner(
            gate,
            lease.owner_id,
            lease.fencing_token,
            timezone.now(),
        )
        if gate.state != SourceMigrationGate.State.QUIESCED:
            raise SourceMigrationOwnershipError(
                "A copy capture can release only a quiesced source gate."
            )
        purpose = gate.purpose
        if purpose not in (SourceMigrationGate.Purpose.COPY_CAPTURE, SourceMigrationGate.Purpose.BACKUP):
            raise SourceMigrationOwnershipError(
                "The source gate is not owned for a copy capture."
            )
        _reopen(gate, actor)
        audit.record(
            actor or gate.actor,
            "tenant_migration.source_gate_capture_released",
            makerspace=gate.makerspace,
            target=gate,
            meta={
                "owner_id": str(lease.owner_id),
                "fencing_token": lease.fencing_token,
                "purpose": purpose,
            },
        )
        return gate.fencing_token


def record_after_release(record, makerspace_id):
    """Write a run's failure after its freeze ended; a paused or archived space may refuse it.

    The release stands either way. A job left unrecorded is ended by the expiry sweep once the space is open.
    """
    try:
        with transaction.atomic():
            record()
    except (APIException, SourceMigrationGateError):
        logger.warning("tenant_migration.failed_run_not_recorded", extra={"makerspace_id": makerspace_id},
                       exc_info=True)


def release_failed_run(lease, *, actor=None):
    """End the freeze of a run whose failure the caller records in this same transaction.

    The caller already holds the space's exclusive source-gate lock. Only the exact owner and
    fencing token of that run are released, so a late worker never touches a newer freeze. An
    expired lease still counts: nobody else can have claimed a gate that carries this token.
    Returns whether the freeze was this run's and is now over.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("A failed run is released together with its recorded failure.")
    gate = _gate_for_update(lease.makerspace_id).first()
    if gate is None or (gate.owner_id, gate.fencing_token) != (lease.owner_id, lease.fencing_token):
        return False
    if gate.state not in (SourceMigrationGate.State.DRAINING, SourceMigrationGate.State.QUIESCED):
        return False
    purpose = gate.purpose
    _reopen(gate, actor)
    audit.record(
        gate.actor,
        "tenant_migration.source_gate_failed_run_released",
        makerspace=gate.makerspace,
        target=gate,
        meta={
            "owner_id": str(lease.owner_id),
            "fencing_token": lease.fencing_token,
            "purpose": purpose,
        },
    )
    return True


def _reopen(gate, actor):
    gate.state = SourceMigrationGate.State.OPEN
    gate.purpose = SourceMigrationGate.Purpose.MIGRATION
    gate.owner_id = None
    gate.fencing_token += 1
    gate.actor = actor or gate.actor
    gate.heartbeat_at = None
    gate.lease_expires_at = None
    gate.presign_drain_until = None
    gate.reopened_at = timezone.now()
    gate.save()
