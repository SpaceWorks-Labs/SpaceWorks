"""The expired export of a closed space is retired once: row, storage charge and audit record."""
from datetime import timedelta

import pytest
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.data_export import storage, tasks
from apps.data_export.models import DataExportJob
from apps.data_export.tasks import purge_expired_exports_task
from apps.makerspaces.models import Makerspace
from apps.operations.sweep_isolation import collect
from apps.tenant_migration.models import SourceMigrationGate
from tests.accounts.account_factories import make_staff

pytestmark = pytest.mark.django_db(transaction=True)
State = SourceMigrationGate.State


def _expired_job(slug, *, gate, archived):
    space = Makerspace.objects.create(name=slug, slug=slug, storage_bytes_used=1000)
    owner = make_staff(space, username=f"{slug}-owner")
    job = DataExportJob.objects.create(
        makerspace=space, requested_by=owner, fidelity="REDACTED", status="available",
        object_key=f"data-exports/{space.pk}/{slug}.zip", expires_at=timezone.now() - timedelta(seconds=5),
        accounted_size_bytes=400)
    if gate is not None:
        SourceMigrationGate.objects.create(
            makerspace=space, state=gate, owner_id=SourceMigrationGate.new_owner_id(), heartbeat_at=timezone.now(),
            lease_expires_at=timezone.now() - timedelta(seconds=1))
    if archived:
        Makerspace.objects.filter(pk=space.pk).update(archived_at=timezone.now())
    return space, job


def _used(space):
    return Makerspace.objects.get(pk=space.pk).storage_bytes_used


def _expiries(space):
    return AuditLog.objects.filter(makerspace=space, action="data_export.expired").count()


@pytest.mark.parametrize("gate, archived", [
    (State.MIGRATED_OUT, True), (State.QUIESCED, False), (None, True),
], ids=["moved-out", "move-stalled", "archived"])
def test_the_row_of_a_closed_space_is_retired_exactly_once(gate, archived, monkeypatch):
    monkeypatch.setattr(storage, "delete_object", lambda key: True)  # also a file an earlier run already removed
    space, job = _expired_job(f"closed-{gate or 'archived'}", gate=gate, archived=archived)
    # "skipped" counts the refusals of the live scan. It still lists a frozen space that is not archived, so
    # that row is refused there and then retired by the closed scan of the same run.
    refused = 1 if gate is not None and not archived else 0
    with collect() as failures:
        assert purge_expired_exports_task.run() == {"deleted": 1, "skipped": refused}
        assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 0}
    assert failures.count == 0
    assert not DataExportJob.objects.filter(pk=job.pk).exists()
    assert (_used(space), _expiries(space)) == (600, 1)


def test_a_file_the_storage_kept_is_counted_and_the_next_run_retires_the_row(monkeypatch):
    space, job = _expired_job("closed-refused", gate=State.MIGRATED_OUT, archived=True)
    monkeypatch.setattr(storage, "delete_object", lambda key: False)
    with collect() as failures:
        assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 1}
    assert failures.count == 1
    assert DataExportJob.objects.filter(pk=job.pk).exists()
    assert (_used(space), _expiries(space)) == (1000, 0)

    monkeypatch.setattr(storage, "delete_object", lambda key: True)
    assert purge_expired_exports_task.run() == {"deleted": 1, "skipped": 0}
    assert (_used(space), _expiries(space)) == (600, 1)


def _running_job(slug, *, gate, archived, deadline, expires):
    space, job = _expired_job(slug, gate=gate, archived=archived)
    DataExportJob.objects.filter(pk=job.pk).update(
        status="running", accounted_size_bytes=0, started_at=timezone.now() - timedelta(hours=2),
        deadline_at=timezone.now() + deadline, expires_at=timezone.now() + expires)
    return space, job


@pytest.mark.parametrize("gate, archived", [(State.MIGRATED_OUT, True), (None, True)], ids=["moved-out", "archived"])
@pytest.mark.parametrize("expires", [timedelta(days=1), -timedelta(seconds=5)], ids=["kept", "expired"])
def test_a_crashed_run_of_a_closed_space_is_retired_exactly_once(gate, archived, expires, monkeypatch):
    removed = []
    monkeypatch.setattr(storage, "delete_object", lambda key: removed.append(key) or True)
    space, job = _running_job(f"crashed-{gate or 'archived'}", gate=gate, archived=archived,
                              deadline=-timedelta(seconds=5), expires=expires)
    with collect() as failures:
        assert purge_expired_exports_task.run() == {"deleted": 1, "skipped": 0}
        assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 0}
    assert failures.count == 0 and removed == [job.object_key]
    assert not DataExportJob.objects.filter(pk=job.pk).exists()
    assert (_used(space), _expiries(space)) == (1000, 1)  # it was never charged


@pytest.mark.parametrize("gate", [State.DRAINING, State.QUIESCED])
def test_the_dead_run_of_a_frozen_space_is_left_for_the_freeze_sweep(gate, monkeypatch):
    from apps.tenant_migration.source_gate_sweep import release_interrupted_freezes

    monkeypatch.setattr(storage, "delete_object", lambda key: True)
    space, job = _running_job(f"frozen-{gate}", gate=gate, archived=False,
                              deadline=-timedelta(seconds=5), expires=timedelta(days=1))
    SourceMigrationGate.objects.filter(pk=space.pk).update(owner_id=job.pk)  # the move's own export
    assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 1}  # refused by the gate, left as it is
    assert release_interrupted_freezes() == 1
    assert SourceMigrationGate.objects.get(pk=space.pk).state == State.OPEN
    assert DataExportJob.objects.get(pk=job.pk).status == "failed"


@pytest.mark.parametrize("gate", [State.DRAINING, State.QUIESCED])
def test_the_file_of_the_dead_run_expires_after_the_freeze_sweep_ended_the_freeze(gate, monkeypatch):
    from apps.tenant_migration.source_gate_sweep import release_interrupted_freezes

    removed = []
    monkeypatch.setattr(storage, "delete_object", lambda key: removed.append(key) or True)
    space, job = _running_job(f"swept-{gate}", gate=gate, archived=False,
                              deadline=-timedelta(seconds=5), expires=timedelta(days=1))
    SourceMigrationGate.objects.filter(pk=space.pk).update(owner_id=job.pk)
    assert release_interrupted_freezes() == 1
    assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 0}
    assert DataExportJob.objects.get(pk=job.pk).status == "failed"

    DataExportJob.objects.filter(pk=job.pk).update(expires_at=timezone.now() - timedelta(seconds=5))
    assert purge_expired_exports_task.run() == {"deleted": 1, "skipped": 0}
    assert job.object_key in removed and not DataExportJob.objects.filter(pk=job.pk).exists()


@pytest.mark.parametrize("gate", [State.DRAINING, State.QUIESCED])
def test_another_crashed_run_of_a_frozen_space_still_loses_its_expired_file(gate, monkeypatch):
    removed = []
    monkeypatch.setattr(storage, "delete_object", lambda key: removed.append(key) or True)
    space, job = _running_job(f"other-{gate}", gate=gate, archived=False,  # the freeze is another run's
                              deadline=-timedelta(seconds=5), expires=-timedelta(seconds=5))
    assert purge_expired_exports_task.run() == {"deleted": 1, "skipped": 1}  # refused live, taken as closed
    assert removed == [job.object_key] and not DataExportJob.objects.filter(pk=job.pk).exists()
    assert _expiries(space) == 1


def test_the_failed_run_that_owns_a_freeze_is_kept_for_the_freeze_sweep(monkeypatch):
    monkeypatch.setattr(storage, "delete_object", lambda key: True)
    space, job = _expired_job("owner-failed", gate=State.DRAINING, archived=False)
    DataExportJob.objects.filter(pk=job.pk).update(status="failed")
    SourceMigrationGate.objects.filter(pk=space.pk).update(owner_id=job.pk)
    assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 1}  # the live scan's refusal
    assert DataExportJob.objects.filter(pk=job.pk).exists()


def test_a_run_inside_its_time_limit_is_left_alone(monkeypatch):
    monkeypatch.setattr(storage, "delete_object", lambda key: pytest.fail("a running export lost its file"))
    _space, job = _running_job("running-archived", gate=None, archived=True,
                               deadline=timedelta(minutes=5), expires=timedelta(days=1))
    assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 0}
    assert DataExportJob.objects.get(pk=job.pk).status == "running"


def test_a_worker_that_still_holds_the_file_keeps_it(monkeypatch):
    monkeypatch.setattr(storage, "delete_object", lambda key: pytest.fail("a running export lost its file"))
    _space, job = _running_job("held-archived", gate=None, archived=True,
                               deadline=-timedelta(seconds=5), expires=timedelta(days=1))
    with storage.export_object_lock(job.object_key):
        assert purge_expired_exports_task.run() == {"deleted": 0, "skipped": 1}
    assert DataExportJob.objects.filter(pk=job.pk).exists()


def test_the_archived_space_query_is_used_by_the_purge_alone():
    """It deliberately skips the servability rule, so nothing that answers somebody may call it."""
    import ast
    from pathlib import Path

    apps_dir = Path(tasks.__file__).resolve().parent.parent
    names = {"archived_expired_jobs", "closed_stale_running_jobs"}
    uses = []
    for path in apps_dir.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if not any(name in source for name in names):
            continue
        for function in ast.walk(ast.parse(source)):
            if isinstance(function, ast.FunctionDef):
                uses += [(path.name, function.name) for node in ast.walk(function)
                         if getattr(node, "id", getattr(node, "attr", None)) in names]
    assert uses == [("tasks.py", "purge_expired_exports_task")] * 2
