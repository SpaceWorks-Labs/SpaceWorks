"""A failed export or capture ends its own write freeze, and only its own (backend-B08 F2). No database."""
from unittest.mock import create_autospec
from contextlib import contextmanager, nullcontext
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from django.core.management.base import CommandError
from django.utils import timezone

from apps.data_export.models import DataExportJob
from apps.tenant_migration import selfhost_move, services_export_job, source_gate_release, source_gate_sweep
from apps.tenant_migration.management.commands import export_tenant_migration_archive as command
from apps.tenant_migration.models_selfhost_move import SelfHostMoveRequest
from apps.tenant_migration.models_source_gate import SourceMigrationGate
from apps.tenant_migration.models_tenant_dump import TenantDumpCapture
from apps.tenant_migration.source_gate import GateLease

State = SourceMigrationGate.State
OWNER = uuid.uuid4()


def _gate(**values):
    now = timezone.now()
    gate = SourceMigrationGate(**{
        "makerspace_id": 7, "state": State.QUIESCED, "owner_id": OWNER, "fencing_token": 3,
        "heartbeat_at": now, "lease_expires_at": now + timedelta(hours=1), **values})
    gate.save = Mock()
    return gate


def _lease(owner=OWNER, token=3):
    return GateLease(7, owner, token, State.QUIESCED, None)


@pytest.fixture
def held(monkeypatch):
    """Let release_failed_run see one in-memory gate row."""
    def hold(gate):
        monkeypatch.setattr(source_gate_release, "connection", SimpleNamespace(in_atomic_block=True))
        monkeypatch.setattr(source_gate_release, "_gate_for_update", lambda _pk: Mock(first=lambda: gate))
        monkeypatch.setattr(SourceMigrationGate, "makerspace", SimpleNamespace(pk=7))
        monkeypatch.setattr(source_gate_release.audit, "record", record)
        return gate
    record = hold.record = Mock()
    return hold


@pytest.mark.parametrize("values", [
    {}, {"state": State.DRAINING}, {"lease_expires_at": timezone.now() - timedelta(hours=5)},
])
def test_the_failed_run_ends_its_own_freeze_even_after_its_lease_ran_out(held, values):
    gate = held(_gate(**values))
    assert source_gate_release.release_failed_run(_lease()) is True
    assert (gate.state, gate.owner_id, gate.fencing_token) == (State.OPEN, None, 4)
    assert held.record.call_args.args[1] == "tenant_migration.source_gate_failed_run_released"


@pytest.mark.parametrize("values", [
    {"fencing_token": 4}, {"owner_id": uuid.uuid4()}, {"state": State.MIGRATED_OUT},
])
def test_a_late_worker_never_releases_a_newer_freeze_or_a_finished_move(held, values):
    gate = held(_gate(**values))
    assert source_gate_release.release_failed_run(_lease()) is False
    gate.save.assert_not_called()
    held.record.assert_not_called()


def test_a_release_outside_the_failure_transaction_is_refused(monkeypatch):
    monkeypatch.setattr(source_gate_release, "connection", SimpleNamespace(in_atomic_block=False))
    with pytest.raises(RuntimeError):
        source_gate_release.release_failed_run(_lease())


# ------------------------------------------------------------------ the console export


@pytest.fixture
def export(monkeypatch):
    """Run the console job with everything outside its own failure handling replaced."""
    module = services_export_job
    job = SimpleNamespace(pk=OWNER, makerspace_id=7, makerspace=object(), requested_by=object(), object_key="k")
    steps = Mock()
    steps.available.return_value = False
    jobs = Mock()
    jobs.filter.return_value = SimpleNamespace(exists=steps.available, first=lambda: job)
    rows = Mock()
    monkeypatch.setattr(module.TenantMigrationExportJob, "objects", rows)
    monkeypatch.setattr(module.DataExportJob, "objects", jobs)
    monkeypatch.setattr(module.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(module, "acquire_exclusive", steps.lock)
    monkeypatch.setattr(module, "release_failed_run", steps.release)

    @contextmanager
    def authority(*claim):
        steps.authority(*claim)
        yield

    monkeypatch.setattr(module, "source_archive_write", authority)
    monkeypatch.setattr(module.export_services, "_claim_job", lambda _pk: job)
    monkeypatch.setattr(module.export_services, "_fail_job", steps.fail)
    monkeypatch.setattr(module.export_services, "_finalize_job", steps.finalize)
    monkeypatch.setattr(module.storage, "upload_archive", steps.upload)

    def build(_space, output, *, on_claim, gate_owner_id, **_kwargs):
        assert gate_owner_id == job.pk
        on_claim(_lease())
        if steps.build_error:
            raise steps.build_error
        with open(output, "wb") as handle:
            handle.write(b"archive")
        return output, {}, "a" * 64

    steps.build_error = None
    monkeypatch.setattr(module, "build_tenant_migration_archive", build)
    return steps


def _names(steps):
    return [call[0] for call in steps.mock_calls if call[0] in {"lock", "fail", "release"}]


@pytest.mark.parametrize("step", ["build", "upload", "finalize"])
def test_a_failed_export_records_the_failure_and_reopens_the_space(export, step):
    if step == "build":
        export.build_error = RuntimeError("no disk")
    else:
        getattr(export, step).side_effect = RuntimeError("no bucket")
    services_export_job.run_migration_export_job(OWNER)
    assert _names(export) == ["lock", "release", "fail"]  # a frozen space refuses the failure write
    assert export.release.call_args.args == (_lease(),)


def test_a_finished_export_keeps_its_freeze(export):
    services_export_job.run_migration_export_job(OWNER)
    assert _names(export) == []
    lease = _lease()  # the result is written under this run's own claim
    export.authority.assert_called_once_with(7, lease.owner_id, lease.fencing_token)
    export.finalize.assert_called_once()


def test_an_export_that_was_recorded_as_available_keeps_its_freeze(export):
    export.finalize.side_effect = RuntimeError("the connection dropped after the commit")
    export.available.return_value = True
    services_export_job.run_migration_export_job(OWNER)
    export.release.assert_not_called()


# ------------------------------------------------------------------ the self-host move


@pytest.mark.parametrize("current,failure,released", [
    (True, "export_failed", True), (True, "", False), (False, "", True),
])
def test_a_failed_or_dropped_move_attempt_ends_its_freeze(monkeypatch, tmp_path, current, failure, released):
    attempt = uuid.uuid4()
    move = Mock(status=SelfHostMoveRequest.Status.EXPORTING, export_attempt=attempt if current else uuid.uuid4())
    locked = Mock()
    locked.select_for_update.return_value.get.return_value = move
    release, lock = Mock(), Mock()
    monkeypatch.setattr(selfhost_move.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(selfhost_move, "lock_related_makerspaces", create_autospec(selfhost_move.lock_related_makerspaces, side_effect=lambda *_a, **_k: locked))
    monkeypatch.setattr(SelfHostMoveRequest, "objects", Mock())
    monkeypatch.setattr(selfhost_move.audit, "record", Mock())
    monkeypatch.setattr("apps.tenant_migration.selfhost_move_notifications.notify_status", Mock())
    monkeypatch.setattr("apps.tenant_migration.gate_locks.acquire_exclusive", lock)
    monkeypatch.setattr("apps.tenant_migration.source_gate_release.release_failed_run", release)
    selfhost_move._finish(uuid.uuid4(), None, path="" if failure else str(tmp_path / "a.age"),
                          failure=failure, attempt=attempt, claimed=[_lease()])
    lock.assert_called_once_with(7)
    assert release.called is released


# ------------------------------------------------------------------ the command


@pytest.mark.parametrize("error,raised", [
    (command.MigrationArchiveError("no"), CommandError), (KeyboardInterrupt(), KeyboardInterrupt),
])
@pytest.mark.parametrize("fresh", [True, False])
def test_a_failed_command_reopens_only_a_freeze_it_made(monkeypatch, tmp_path, error, raised, fresh):
    output = tmp_path / "space.age"
    release = Mock(return_value=True)

    def build(_space, _output, *, on_claim, **_kwargs):
        output.write_bytes(b"built")
        if fresh:
            on_claim(_lease())
        return output, {"source": {"gate": {}}}, "a" * 64

    monkeypatch.setattr(command.Makerspace, "objects", Mock())
    monkeypatch.setattr(command, "export_notice", lambda _space_id: "")  # reads the database (decision 2374)
    monkeypatch.setattr(command, "build_tenant_migration_archive", build)
    monkeypatch.setattr(command, "record_command_archive", Mock(side_effect=error))
    monkeypatch.setattr(command, "acquire_exclusive", Mock())
    monkeypatch.setattr(command, "release_failed_run", release)
    monkeypatch.setattr(command.transaction, "atomic", lambda: nullcontext())
    with pytest.raises(raised):
        command.Command().handle(makerspace="space", output=str(output), owner_id=OWNER)
    assert release.called is fresh
    assert output.exists() is not fresh


# ------------------------------------------------------------------ a killed worker


@pytest.fixture
def owner_run(monkeypatch):
    def own(job=None, capture=None, failed_move=False):
        jobs, captures, moves = Mock(), Mock(), Mock()
        jobs.select_related.return_value.filter.return_value.first.return_value = job
        captures.filter.return_value.first.return_value = capture
        moves.filter.return_value.exists.return_value = failed_move
        monkeypatch.setattr(DataExportJob, "objects", jobs)
        monkeypatch.setattr(TenantDumpCapture, "objects", captures)
        monkeypatch.setattr(SelfHostMoveRequest, "objects", moves)
        fail_job, fail_capture = Mock(return_value=True), Mock()
        monkeypatch.setattr(source_gate_sweep.export_services, "_fail_job", fail_job)
        monkeypatch.setattr("apps.tenant_migration.tenant_dump_capture._fail_capture", fail_capture)
        return fail_job, fail_capture
    return own


def _ended(gate, now):
    """Whether the sweep would release this freeze; a run found dead is then recorded as failed."""
    record = source_gate_sweep._record_of_ended_run(gate, now)
    if record is None:
        return False
    record()
    return True


@pytest.mark.parametrize("status,late,over,fails", [
    ("RUNNING", True, True, True), ("RUNNING", False, False, False),
    ("FAILED", False, True, False), ("AVAILABLE", True, False, False),
])
def test_the_sweep_fails_a_dead_export_and_keeps_a_finished_one(owner_run, status, late, over, fails):
    now = timezone.now()
    job = SimpleNamespace(status=getattr(DataExportJob.Status, status),
                          deadline_at=now + timedelta(minutes=-1 if late else 1))
    fail_job, _ = owner_run(job=job)
    assert _ended(_gate(), now) is over
    assert fail_job.called is fails


@pytest.mark.parametrize("status,expired,over,fails", [
    ("CAPTURING", True, True, True), ("CAPTURING", False, False, False), ("CAPTURED", False, False, False),
    ("CAPTURED", True, True, False), ("FAILED", False, True, False),
])
def test_the_sweep_fails_a_dead_capture_only_after_its_lease(owner_run, status, expired, over, fails):
    now = timezone.now()
    capture = SimpleNamespace(pk=OWNER, status=getattr(TenantDumpCapture.Status, status))
    _, fail_capture = owner_run(capture=capture)
    gate = _gate(lease_expires_at=now + timedelta(minutes=-1 if expired else 1))
    assert _ended(gate, now) is over
    assert fail_capture.called is fails


@pytest.mark.parametrize("failed_move", [True, False])
def test_the_sweep_leaves_a_freeze_no_known_run_made(owner_run, failed_move):
    owner_run(failed_move=failed_move)
    assert _ended(_gate(), timezone.now()) is failed_move


def test_one_space_that_cannot_be_released_does_not_keep_the_others_frozen(monkeypatch):
    """B08-r2 F6."""
    closed = Mock()
    closed.order_by.return_value.values_list.return_value = [1, 2]
    closed.filter.side_effect = lambda pk: Mock(first=lambda: SimpleNamespace(pk=pk))
    monkeypatch.setattr(SourceMigrationGate, "objects", Mock(filter=lambda **_k: closed))
    monkeypatch.setattr(source_gate_sweep.transaction, "atomic", lambda: nullcontext())
    monkeypatch.setattr(source_gate_sweep, "try_acquire_exclusive", lambda _pk: True)
    monkeypatch.setattr(source_gate_sweep, "_record_of_ended_run", lambda _gate, _now: lambda: None)
    monkeypatch.setattr(source_gate_sweep, "_lease", lambda gate: gate.pk)

    def release(pk):
        if pk == 1:
            raise RuntimeError("broken row")
        return True

    monkeypatch.setattr(source_gate_sweep, "release_failed_run", release)
    assert source_gate_sweep.release_interrupted_freezes() == 1


@pytest.mark.parametrize("owner,frozen,lock,held", [
    (None, True, False, True), (OWNER, False, False, True), (OWNER, True, True, True), (OWNER, True, False, False),
])
def test_a_new_attempt_waits_only_for_an_earlier_run_that_is_still_at_work(monkeypatch, owner, frozen, lock, held):
    rows = Mock()
    rows.filter.return_value.exists.return_value = frozen
    monkeypatch.setattr(SourceMigrationGate, "objects", rows)
    monkeypatch.setattr(source_gate_sweep, "try_acquire_exclusive", lambda _pk: lock)
    assert source_gate_sweep.hold_freeze_of(7, owner) is held


def test_the_artifact_sweep_runs_the_freeze_sweep():
    import inspect

    from apps.tenant_migration import tasks
    assert "release_interrupted_freezes" in inspect.getsource(tasks.sweep_tenant_migration_artifacts_task)
