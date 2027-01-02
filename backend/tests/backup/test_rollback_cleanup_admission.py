"""Age never authorizes deleting recovery material from an uncertain restore."""
from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.utils import timezone

from apps.backup import object_restore_cleanup as cleanup
from apps.backup.models import BackupArchive, DeploymentRecoveryState, RestoreOperation, RestoreRollbackObject

pytestmark = pytest.mark.django_db


def recovery_row(stage, *, terminal=True, key="expiry"):
    archive = BackupArchive.objects.create(scope=BackupArchive.Scope.DEPLOYMENT,
        object_key=f"backup-archives/deployment/{key}.age", expires_at=timezone.now() + timedelta(days=1))
    restore = RestoreOperation.objects.create(archive=archive,
        kind=RestoreOperation.Kind.ROLLBACK_IN_PLACE, stage=stage,
        completed_at=timezone.now() if terminal else None)
    row = RestoreRollbackObject.objects.create(restore=restore, bucket_kind="private",
        source_key="evidence/restore.jpg", copy_key="rollback/retained/restore.jpg",
        expires_at=timezone.now() - timedelta(days=30))
    return restore, row


# Owner decision #42: full servers keep removing expired copies of failed/aborted
# restores (tests/backup/test_archive_retention_purge.py); only in-flight restores
# keep their aged recovery material.
@pytest.mark.parametrize("stage", [RestoreOperation.Stage.ROLLING_BACK, RestoreOperation.Stage.OBJECTS_RESTORING])
def test_aged_inflight_restore_is_preserved(monkeypatch, settings, tmp_path, stage):
    from apps.backup import storage

    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    _restore, row = recovery_row(stage)
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
    monkeypatch.setattr(storage, "client", lambda: pytest.fail("an in-flight restore reached storage"))
    assert cleanup.cleanup_expired_rollback_objects() == 0
    assert RestoreRollbackObject.objects.filter(pk=row.pk).exists()


def test_terminal_cleanup_requires_no_active_recovery_and_deletes_once(monkeypatch, settings, tmp_path):
    from apps.backup import storage

    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    restore, row = recovery_row(RestoreOperation.Stage.COMPLETED)
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "quiesced", "active_restore": restore})
    deleted = []
    monkeypatch.setattr(storage, "client", lambda: SimpleNamespace())
    monkeypatch.setattr("apps.backup.object_restore.delete_all_versions", lambda _client, **values: deleted.append(values))
    assert cleanup.cleanup_expired_rollback_objects() == 0
    assert not deleted
    DeploymentRecoveryState.objects.filter(pk=1).update(mode="normal", active_restore=None)
    assert cleanup.cleanup_expired_rollback_objects() == 1
    assert cleanup.cleanup_expired_rollback_objects() == 0
    assert deleted == [{"bucket": settings.AWS_STORAGE_BUCKET_NAME, "key": row.copy_key}]
    assert not RestoreRollbackObject.objects.filter(pk=row.pk).exists()


def test_archived_rollback_cleanup_holds_authority_through_accounting(monkeypatch, settings, tmp_path):
    from apps.backup import storage
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    from tests.write_admission_census.race import change_state

    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    space = Makerspace.objects.create(slug="archived-rollback-cleanup", name="Archived cleanup",
                                      archived_at=timezone.now(), storage_bytes_used=23)
    _, row = recovery_row(RestoreOperation.Stage.COMPLETED)
    row.makerspace, row.size_bytes = space, 13
    row.save(update_fields=["makerspace", "size_bytes"])
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
    deleted = []
    monkeypatch.setattr(storage, "client", lambda: SimpleNamespace())
    monkeypatch.setattr("apps.backup.object_restore.delete_all_versions", lambda _client, **values: deleted.append(values))

    change_state(space.pk, "quiesced")
    assert cleanup.cleanup_expired_rollback_objects() == 0
    space.refresh_from_db()
    assert space.storage_bytes_used == 23 and not deleted
    assert RestoreRollbackObject.objects.filter(pk=row.pk).exists()

    SourceMigrationGate.objects.filter(makerspace=space).delete()
    assert cleanup.cleanup_expired_rollback_objects() == 1
    assert cleanup.cleanup_expired_rollback_objects() == 0
    assert deleted == [{"bucket": settings.AWS_STORAGE_BUCKET_NAME, "key": row.copy_key}]
    space.refresh_from_db()
    assert space.storage_bytes_used == 10
    assert not RestoreRollbackObject.objects.filter(pk=row.pk).exists()


def test_copies_end_in_every_closed_space_and_only_a_running_move_or_import_waits(monkeypatch, settings, tmp_path):
    """The rule of decision 2477 for backups; a waiting space holds up none of the spaces behind it."""
    from apps.audit.models import AuditLog
    from apps.backup import storage
    from apps.makerspaces.models import Makerspace
    from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate

    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
    deleted = []
    monkeypatch.setattr(storage, "client", lambda: SimpleNamespace())
    monkeypatch.setattr("apps.backup.object_restore.delete_all_versions", lambda _client, **values: deleted.append(values))
    now, rows = timezone.now(), {}

    def gate(space, state, purpose="migration", lease=timedelta(hours=1)):
        Gate.objects.update_or_create(makerspace=space, defaults={
            "state": state, "purpose": purpose, "owner_id": Gate.new_owner_id(), "heartbeat_at": now,
            "lease_expires_at": now + lease})

    for name, values in {
        "moving": {}, "importing": {"lifecycle_state": "importing"}, "paused": {"lifecycle_state": "suspended"},
        "archived": {"archived_at": now}, "aborted": {"lifecycle_state": "aborted"}, "moved-out": {},
        "stalled-move": {}, "being-backed-up": {}, "open": {},
    }.items():
        space = Makerspace.objects.create(slug=f"copies-{name}", name=name, storage_bytes_used=23, **values)
        _, row = recovery_row(RestoreOperation.Stage.COMPLETED, key=f"copies-{name}")
        row.makerspace, row.size_bytes = space, 13
        row.save(update_fields=["makerspace", "size_bytes"])
        rows[name] = row
    gate(rows["moving"].makerspace, "quiesced")
    gate(rows["moved-out"].makerspace, "migrated_out")
    gate(rows["stalled-move"].makerspace, "quiesced", lease=-timedelta(seconds=1))
    gate(rows["being-backed-up"].makerspace, "quiesced", "backup")

    def state():
        left = {name for name, row in rows.items() if RestoreRollbackObject.objects.filter(pk=row.pk).exists()}
        for name, row in rows.items():
            row.makerspace.refresh_from_db()
            assert row.makerspace.storage_bytes_used == (23 if name in left else 10), name
            told = AuditLog.objects.filter(makerspace=row.makerspace, action="backup.rollback_object_pruned").count()
            assert told == int(name not in left), name
        return left

    assert cleanup.cleanup_expired_rollback_objects() == 7
    assert state() == {"moving", "importing"} and len(deleted) == 7

    gate(rows["moving"].makerspace, "migrated_out")
    Makerspace.objects.filter(pk=rows["importing"].makerspace_id).update(lifecycle_state="aborted")
    assert cleanup.cleanup_expired_rollback_objects() == 2
    assert not state() and len(deleted) == 9


@pytest.mark.parametrize("limit, runs", [(100, 1), (1, 3)])
def test_a_row_that_always_fails_does_not_stop_the_rows_behind_it(monkeypatch, settings, tmp_path, limit, runs):
    """Its failure used to roll the place in the list back with it, so every later run began at the same row."""
    from apps.operations import sweep_isolation

    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
    rows = [recovery_row(RestoreOperation.Stage.COMPLETED, key=f"expiry-{number}")[1] for number in range(3)]
    broken = rows[0] if limit == 1 else rows[1]
    real = cleanup._clean_row

    def clean(object_id, *args, **kwargs):
        if object_id == broken.pk:
            raise RuntimeError("broken row")
        return real(object_id, *args, **kwargs)

    monkeypatch.setattr(cleanup, "_clean_row", clean)
    monkeypatch.setattr("apps.backup.storage.client", lambda: SimpleNamespace())
    monkeypatch.setattr("apps.backup.object_restore.delete_all_versions", lambda _client, **values: None)
    with sweep_isolation.collect() as failures:
        assert sum(cleanup.cleanup_expired_rollback_objects(limit=limit) for _run in range(runs)) == 2

    assert failures.count == 1 and failures.job == "backup.rollback_cleanup"
    assert list(RestoreRollbackObject.objects.values_list("pk", flat=True)) == [broken.pk]
