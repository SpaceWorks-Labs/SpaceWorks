"""Prove that a source stayed frozen since the archive behind a pairing was made.

Every export records the owner and fencing token of the gate it closed: a console export in
its job manifest, the command-line export on the gate row itself. Reopening the gate (or
claiming it again) changes the token, so comparing the two answers "could anything have been
written after this archive?" without looking at a single tenant row. A pairing whose archive
has no record is refused: export again and pair again.
"""

import uuid

from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext, gettext_lazy

from apps.audit import services as audit
from apps.data_export.models import DataExportJob

from .gate_errors import SourceMigrationOwnershipError
from .gate_locks import acquire_exclusive
from .models_protocol import TenantMigrationExportJob
from .models_source_gate import SourceMigrationGate
from .protocol_errors import TransitionConflictError
from .source_gate import _gate_for_update, _require_live_owner

EXPORT_AGAIN = gettext_lazy(
    "The source space may have changed since this archive was made. Export again and pair again."
)
State = SourceMigrationGate.State


def parse_authority(value):
    """``(owner_id, fencing_token)`` from a recorded gate, or None when it is not usable."""
    try:
        owner_id = uuid.UUID(str(value["owner_id"]))
        fencing_token = int(value["fencing_token"])
    except (KeyError, TypeError, ValueError):
        return None
    return (owner_id, fencing_token) if fencing_token >= 1 else None


def manifest_authority(manifest):
    source = manifest.get("source") if isinstance(manifest, dict) else None
    return parse_authority(source.get("gate")) if isinstance(source, dict) else None


def require_archive_authority(gate, archive_digest):
    """The recorded authority of this archive, when the closed gate still carries it exactly.

    The caller holds the tenant's exclusive source-gate lock and the makerspace row lock.
    """
    current = (gate.owner_id, gate.fencing_token)
    if gate.purpose == SourceMigrationGate.Purpose.MIGRATION and current in _recorded(gate, archive_digest):
        return current
    raise TransitionConflictError(gettext(EXPORT_AGAIN))


def _recorded(gate, archive_digest):
    manifests = TenantMigrationExportJob.objects.filter(
        export_job__makerspace_id=gate.makerspace_id,
        export_job__status=DataExportJob.Status.AVAILABLE,
        archive_digest=archive_digest,
    ).values_list("export_job__manifest", flat=True)
    found = [manifest_authority(manifest) for manifest in manifests]
    found += [
        parse_authority(record) for record in gate.archive_records
        if isinstance(record, dict) and record.get("archive_digest") == archive_digest
    ]
    return {authority for authority in found if authority is not None}


@transaction.atomic
def record_command_archive(makerspace, archive_digest, authority):
    """Give a command-line export, which has no job row, the same record a console export has."""
    parsed = parse_authority(authority)
    if parsed is None:
        raise SourceMigrationOwnershipError("The archive has no valid source-gate authority.")
    acquire_exclusive(makerspace.pk)
    gate = _gate_for_update(makerspace.pk).get()
    _require_live_owner(gate, *parsed, timezone.now())
    if gate.state != State.QUIESCED:
        raise SourceMigrationOwnershipError("Only a quiesced source can record an archive.")
    record = {
        "archive_digest": archive_digest,
        "owner_id": str(parsed[0]),
        "fencing_token": parsed[1],
    }
    if record in gate.archive_records:
        return
    gate.archive_records = [*gate.archive_records, record]
    gate.save(update_fields=("archive_records", "updated_at"))
    audit.record(
        gate.actor,
        "tenant_migration.source_gate_archive_recorded",
        makerspace=makerspace,
        target=gate,
        meta={"archive_digest": archive_digest, "fencing_token": parsed[1]},
    )


def source_freeze(export_job, *, now=None):
    """``(state, seconds_left)`` of the write freeze behind one finished export.

    ``held``: cutover is possible and the lease can be renewed. ``expired``: the lease ran out,
    so writes stay refused but cutover is too, until an operator reopens the space. ``stale``:
    the gate was reopened or claimed again, so the archive may be out of date.
    """
    if export_job.status != DataExportJob.Status.AVAILABLE:
        return None, None
    gate = getattr(export_job.makerspace, "source_migration_gate", None)
    authority = manifest_authority(export_job.manifest)
    if gate is None or authority is None or authority != (gate.owner_id, gate.fencing_token):
        return "stale", None
    if gate.state == State.MIGRATED_OUT:
        return "migrated_out", None
    seconds = (gate.lease_expires_at - (now or timezone.now())).total_seconds()
    return ("held", int(seconds)) if seconds > 0 else ("expired", None)
