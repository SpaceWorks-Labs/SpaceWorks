"""The step from a drained source gate to a closed one, shared by a move, a copy and a one-space backup."""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit

from .gate_errors import SourceMigrationOwnershipError
from .gate_locks import acquire_exclusive
from .models_source_gate import SourceMigrationGate
from .source_gate import _gate_for_update, _require_live_owner


def mark_quiesced(lease, *, actor=None):
    """Stamp QUIESCED in a short row-locking transaction once the upload addresses have ended.

    Object storage and export work happen only after this commits, so no external I/O runs under this row lock.
    """
    with transaction.atomic():
        acquire_exclusive(lease.makerspace_id)
        gate = _gate_for_update(lease.makerspace_id).get()
        _require_live_owner(gate, lease.owner_id, lease.fencing_token, timezone.now())
        if gate.state == SourceMigrationGate.State.DRAINING:
            gate.state = SourceMigrationGate.State.QUIESCED
            gate.quiesced_at = timezone.now()
            gate.save(update_fields=("state", "quiesced_at", "updated_at"))
            audit.record(
                actor or gate.actor,
                "tenant_migration.source_quiesced",
                makerspace=gate.makerspace,
                target=gate,
                meta={
                    "owner_id": str(lease.owner_id),
                    "fencing_token": lease.fencing_token,
                    "purpose": gate.purpose,
                },
            )
        elif gate.state != SourceMigrationGate.State.QUIESCED:
            raise SourceMigrationOwnershipError(
                "The source gate is not resumable at the snapshot step."
            )


def renew_closed(lease):
    """Give a gate that this run closed a full lease again, also when the old one ran out during a long copy.

    Owner and fencing token decide: nobody can have opened or claimed a gate that still carries them, so the space
    has been still all the time (the same rule as ``release_failed_run``).
    """
    with transaction.atomic():
        gate = _gate_for_update(lease.makerspace_id).first()
        if (gate is None or (gate.owner_id, gate.fencing_token) != (lease.owner_id, lease.fencing_token)
                or gate.state != SourceMigrationGate.State.QUIESCED):
            raise SourceMigrationOwnershipError("This run no longer holds the space closed.")
        gate.heartbeat_at = timezone.now()
        gate.lease_expires_at = gate.heartbeat_at + timedelta(seconds=settings.TENANT_MIGRATION_GATE_LEASE_SECONDS)
        gate.save(update_fields=("heartbeat_at", "lease_expires_at", "updated_at"))
