"""ci-51977956855: a key job retires its old key only while no copy of the space can start. No database."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from apps.encryption import rekey_tasks
from apps.operations.cloud_jobs import rotation
from apps.tenant_migration import gate_runtime
from apps.tenant_migration.gate_errors import SourceMigrationGateClosed


@pytest.fixture
def world(monkeypatch):
    state = SimpleNamespace(held=False, closed=False, finished=[])

    @contextmanager
    def boundary(makerspace_id):
        if state.closed:
            raise SourceMigrationGateClosed("frozen")
        state.held = True
        try:
            yield
        finally:
            state.held = False

    @contextmanager
    def fanout(makerspace_id, *, operation, counts):
        yield True

    job = SimpleNamespace(pk=1, makerspace_id=7, status="running", refresh_from_db=lambda: None)
    monkeypatch.setattr(rotation, "batch", lambda *args: [job])
    monkeypatch.setattr(rekey_tasks, "_locked", lambda pk: True)
    monkeypatch.setattr(rekey_tasks, "_unlock", lambda pk: None)
    monkeypatch.setattr(rekey_tasks, "advance", lambda job, budget: True)
    monkeypatch.setattr(rekey_tasks, "_record_failure", lambda job, exc: pytest.fail(repr(exc)))
    monkeypatch.setattr(rekey_tasks, "finish", lambda job: state.finished.append(state.held))
    monkeypatch.setattr(gate_runtime, "boundary_tenant_write", boundary)
    monkeypatch.setattr(gate_runtime, "fanout_tenant_write", fanout)
    return state


def test_the_old_key_is_retired_under_the_source_gate(world):
    assert rekey_tasks.advance_running() == 0
    assert world.finished == [True]


def test_a_space_frozen_after_its_last_chunk_finishes_on_a_later_tick(world):
    world.closed = True
    assert rekey_tasks.advance_running() == 0 and world.finished == []
    world.closed = False
    rekey_tasks.advance_running()
    assert world.finished == [True]
