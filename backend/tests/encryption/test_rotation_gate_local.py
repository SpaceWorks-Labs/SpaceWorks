"""The key-change gate, without a database: it refuses a copy or a move, and nothing else."""

from unittest.mock import Mock

import pytest
from django.core.exceptions import ValidationError

from apps.encryption import rotation_gate
from apps.tenant_migration import gate_locks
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


def test_a_lock_the_request_already_holds_is_not_asked_for_again(monkeypatch):
    """Review G2-7: a second request queues behind a waiting copy, which waits for the first."""
    def held(lock):
        lock.acquired = True

    monkeypatch.setattr(gate_locks._BoundarySharedLock, "acquire", held)
    monkeypatch.setattr(gate_locks._BoundarySharedLock, "release", lambda lock: None)
    gates, spaces, again = Mock(), Mock(), Mock()
    gates.filter.return_value.values_list.return_value.first.return_value = None
    spaces.filter.return_value.exists.return_value = False
    monkeypatch.setattr(SourceMigrationGate, "objects", gates)
    monkeypatch.setattr(rotation_gate.Makerspace, "objects", spaces)
    monkeypatch.setattr(rotation_gate, "acquire_shared", again)
    with gate_locks.shared_boundary(7):
        rotation_gate.hold_for_key_change(7)
    again.assert_not_called()
    rotation_gate.hold_for_key_change(7)  # outside it the lock is taken
    again.assert_called_once_with(7)
