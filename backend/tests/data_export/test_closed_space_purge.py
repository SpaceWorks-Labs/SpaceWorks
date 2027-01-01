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
    with collect() as failures:
        assert purge_expired_exports_task.run() == {"deleted": 1, "skipped": 0}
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


def test_the_archived_space_query_is_used_by_the_purge_alone():
    """It deliberately skips the servability rule, so nothing that answers somebody may call it."""
    import ast
    from pathlib import Path

    apps_dir = Path(tasks.__file__).resolve().parent.parent
    uses = []
    for path in apps_dir.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        if "archived_expired_jobs" not in source:
            continue
        for function in ast.walk(ast.parse(source)):
            if isinstance(function, ast.FunctionDef):
                uses += [(path.name, function.name) for node in ast.walk(function)
                         if getattr(node, "id", getattr(node, "attr", None)) == "archived_expired_jobs"]
    assert uses == [("tasks.py", "purge_expired_exports_task")]
