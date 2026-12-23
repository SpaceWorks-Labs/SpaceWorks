"""Archive authority without a database: what counts as "still the freeze this archive was made under"."""
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from django.utils import timezone

from apps.data_export.models import DataExportJob
from apps.tenant_migration import cutover_authority as authority
from apps.tenant_migration import services_export_job as exports
from apps.tenant_migration.gate_errors import SourceMigrationOwnershipError
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_migration.protocol_errors import TransitionConflictError

DIGEST = "a" * 64
OWNER = uuid.uuid4()
State = SourceMigrationGate.State


def _gate(**values):
    now = timezone.now()
    return SourceMigrationGate(**{
        "makerspace_id": 7, "state": State.QUIESCED, "owner_id": OWNER, "fencing_token": 3,
        "purpose": SourceMigrationGate.Purpose.MIGRATION, "heartbeat_at": now,
        "lease_expires_at": now + timedelta(hours=1), **values,
    })


def _record(owner=OWNER, token=3, digest=DIGEST):
    return {"archive_digest": digest, "owner_id": str(owner), "fencing_token": token}


def _manifest(owner=OWNER, token=3):
    return {"source": {"gate": {"owner_id": str(owner), "fencing_token": token}}}


@pytest.fixture
def console_exports(monkeypatch):
    manifests = []
    query = Mock()
    query.filter.return_value.values_list.side_effect = lambda *_a, **_k: list(manifests)
    monkeypatch.setattr(authority.TenantMigrationExportJob, "objects", query)
    return manifests


def test_console_and_command_line_records_both_prove_the_freeze(console_exports):
    assert authority.require_archive_authority(_gate(archive_records=[_record()]), DIGEST) == (OWNER, 3)
    console_exports.append(_manifest())
    assert authority.require_archive_authority(_gate(archive_records=[]), DIGEST) == (OWNER, 3)


@pytest.mark.parametrize("records", [
    [],
    [_record(token=2)],
    [_record(owner=uuid.uuid4())],
    [_record(digest="b" * 64)],
    ["not a record", {"archive_digest": DIGEST}, _record(token=0)],
])
def test_an_archive_without_a_matching_record_is_refused(console_exports, records):
    console_exports.append(_manifest(token=2))
    with pytest.raises(TransitionConflictError, match="Export again and pair again"):
        authority.require_archive_authority(_gate(archive_records=records), DIGEST)


def test_a_dump_capture_freeze_never_proves_a_cutover(console_exports):
    gate = _gate(purpose=SourceMigrationGate.Purpose.COPY_CAPTURE, archive_records=[_record()])
    with pytest.raises(TransitionConflictError):
        authority.require_archive_authority(gate, DIGEST)


def _export(gate, *, status=DataExportJob.Status.AVAILABLE, manifest=None):
    return SimpleNamespace(
        status=status, manifest=_manifest() if manifest is None else manifest,
        makerspace=SimpleNamespace(source_migration_gate=gate) if gate else SimpleNamespace(),
    )


def test_the_move_screen_is_told_the_state_of_the_freeze():
    now = timezone.now()
    gate = _gate(lease_expires_at=now + timedelta(seconds=90))
    assert authority.source_freeze(_export(gate), now=now) == ("held", 90)
    assert authority.source_freeze(_export(gate), now=now + timedelta(seconds=90)) == ("expired", None)
    assert authority.source_freeze(_export(_gate(state=State.MIGRATED_OUT)), now=now) == ("migrated_out", None)
    for stale in (_export(None), _export(_gate(fencing_token=4)), _export(gate, manifest={}),
                  _export(_gate(state=State.OPEN, owner_id=None, fencing_token=4))):
        assert authority.source_freeze(stale, now=now) == ("stale", None)
    assert authority.source_freeze(_export(gate, status=DataExportJob.Status.PENDING), now=now) == (None, None)


def test_renewing_a_lost_freeze_says_what_to_do_and_never_closes_the_gate(monkeypatch):
    row = SimpleNamespace(
        pk=1, archive_digest=DIGEST,
        export_job=SimpleNamespace(status=DataExportJob.Status.AVAILABLE, manifest=_manifest(), makerspace_id=7),
    )
    query = Mock()
    query.select_related.return_value.get.return_value = row
    monkeypatch.setattr(exports, "TenantMigrationExportJob", SimpleNamespace(objects=query))
    claim = Mock()
    monkeypatch.setattr(exports.source_gate, "claim", claim)
    monkeypatch.setattr(exports.source_gate, "heartbeat", Mock(side_effect=SourceMigrationOwnershipError("stale")))
    with pytest.raises(SourceMigrationOwnershipError, match="Export again and pair again"):
        exports.claim_completed_export(migration_export=row, actor=SimpleNamespace(is_superuser=True))
    claim.assert_not_called()
