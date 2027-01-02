"""A held gate lock is never asked for a second time (review G2-13), without a database."""
from unittest.mock import Mock

import pytest

from apps.tenant_migration import gate_locks, gate_runtime


@pytest.mark.parametrize("in_transaction", [False, True])
def test_gate_calls_inside_a_plain_boundary_take_no_second_lock(monkeypatch, in_transaction):
    def held(lock):
        lock.acquired = True

    monkeypatch.setattr(gate_locks._BoundarySharedLock, "acquire", held)
    monkeypatch.setattr(gate_locks._BoundarySharedLock, "release", lambda lock: None)
    state, again, opened = Mock(), Mock(), Mock()
    monkeypatch.setattr(gate_runtime, "_assert_gate_state", state)
    monkeypatch.setattr(gate_runtime, "acquire_shared", again)
    monkeypatch.setattr(gate_runtime, "in_domain_transaction", lambda: in_transaction)
    with gate_locks.shared_boundary(7):
        monkeypatch.setattr(gate_runtime, "shared_boundary", opened)
        gate_runtime.assert_write_allowed(7)
        with gate_runtime.boundary_tenant_write(7):
            pass
    again.assert_not_called()
    opened.assert_not_called()
    assert state.call_count == 2  # the gate itself is still read
