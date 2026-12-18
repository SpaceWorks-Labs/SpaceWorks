import pytest

from apps.audit.models import AuditLog
from apps.backup import object_restore, storage
from apps.backup.models import DeploymentRecoveryState, RestoreRollbackObject
from apps.makerspaces import limits
from tests.fork_parity.test_fx_l_storage import _restore, _rollback_row, make_space


@pytest.mark.django_db(transaction=True)
def test_host_sweep_resumes_after_provider_failure_and_retries_after_wrap(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    restore = _restore("completed")
    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal"})
    first_space, second_space = make_space("cursor-first"), make_space("cursor-second")
    first, second = _rollback_row(restore, first_space), _rollback_row(restore, second_space)
    limits.add_storage(first_space, first.size_bytes)
    limits.add_storage(second_space, second.size_bytes)
    attempts = []
    blocked = {first.copy_key}

    def delete_versions(_client, *, bucket, key):
        attempts.append(key)
        if key in blocked:
            raise OSError("temporary provider failure")

    monkeypatch.setattr(storage, "client", object)
    monkeypatch.setattr(object_restore, "delete_all_versions", delete_versions)

    assert object_restore.cleanup_expired_rollback_objects(limit=1) == 0
    assert attempts == [first.copy_key]
    assert object_restore.cleanup_expired_rollback_objects(limit=1) == 1
    first_space.refresh_from_db()
    second_space.refresh_from_db()
    assert (first_space.storage_bytes_used, second_space.storage_bytes_used) == (first.size_bytes, 0)
    assert list(RestoreRollbackObject.objects.values_list("copy_key", flat=True)) == [first.copy_key]
    assert AuditLog.objects.filter(action="backup.rollback_object_pruned").count() == 1

    blocked.clear()
    assert object_restore.cleanup_expired_rollback_objects(limit=1) == 0
    assert object_restore.cleanup_expired_rollback_objects(limit=1) == 1
    assert attempts == [first.copy_key, second.copy_key, first.copy_key]
    assert not RestoreRollbackObject.objects.exists()
    first_space.refresh_from_db()
    assert first_space.storage_bytes_used == 0
    assert AuditLog.objects.filter(action="backup.rollback_object_pruned").count() == 2
