"""The key-change gate, without a database: it refuses a copy or a move, and nothing else."""

from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError

from apps.encryption import rotation_gate
from apps.tenant_migration.models_source_gate import SourceMigrationGate

State = SourceMigrationGate.State


@pytest.mark.parametrize("state,importing,says", [
    (None, False, None), (State.OPEN, False, None), (State.DRAINING, False, "being copied"),
    (State.QUIESCED, False, "being copied"), (State.MIGRATED_OUT, False, "moved to another server"),
    (None, True, "being copied"),
])
def test_only_a_copy_or_a_move_refuses_a_key_change(monkeypatch, state, importing, says):
    gates, spaces, lock = Mock(), Mock(), Mock()
    gates.filter.return_value.values_list.return_value.first.return_value = state
    spaces.filter.return_value.exists.return_value = importing
    monkeypatch.setattr(SourceMigrationGate, "objects", gates)
    monkeypatch.setattr(rotation_gate.Makerspace, "objects", spaces)
    monkeypatch.setattr(rotation_gate, "acquire_shared", lock)
    if says is None:
        rotation_gate.hold_for_key_change(7)
    else:
        with pytest.raises(ValidationError, match=says):
            rotation_gate.hold_for_key_change(7)
    lock.assert_called_once_with(7)
