"""A space with writes paused takes no audit row, and never stops a ledger download (database-free)."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from apps.operations import ledger_audit
from apps.tenant_migration import gate_runtime


@contextmanager
def _gate(space_id, *, operation, counts):
    yield space_id != 4


class LedgerAuditMovingSpaceTests(SimpleTestCase):
    def test_the_others_are_recorded_and_the_skipped_one_is_noted_on_the_platform(self):
        with patch.object(ledger_audit, "fanout_tenant_write", _gate), \
                patch.object(ledger_audit.transaction, "atomic", nullcontext), \
                patch.object(ledger_audit, "lock_makerspaces", autospec=True), \
                patch.object(ledger_audit.Makerspace.objects, "get", side_effect=lambda pk: f"space-{pk}"), \
                patch.object(ledger_audit.audit, "record") as record:
            ledger_audit.record_ledger_download(None, [4, 6], "csv", SimpleNamespace(filters={}))

        recorded, note = record.call_args_list
        self.assertEqual(recorded.kwargs["makerspace"], "space-6")
        self.assertNotIn("makerspace", note.kwargs)
        self.assertEqual(note.kwargs["target"], "space-4")
        self.assertEqual(note.kwargs["meta"]["not_recorded_in_space"], "writes_paused")

    def test_a_backup_holding_the_gate_is_not_called_a_move(self):
        # The real fan-out: whatever holds the gate, a move or a backup, it answers the same "skip this space".
        closed = gate_runtime.SourceMigrationGateClosed("held", purpose=gate_runtime.SourceMigrationGate.Purpose.BACKUP)
        with patch.object(gate_runtime, "boundary_tenant_write", side_effect=closed), \
                patch.object(ledger_audit.Makerspace.objects, "get", side_effect=lambda pk: f"space-{pk}"), \
                patch.object(ledger_audit.audit, "record") as record:
            ledger_audit.record_ledger_download(None, [4], "csv", SimpleNamespace(filters={}))

        record.assert_called_once()
        self.assertEqual(record.call_args.kwargs["meta"]["not_recorded_in_space"], "writes_paused")
