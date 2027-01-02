"""Archive, rollback-copy and export retention at exact deadlines."""
from contextlib import nullcontext
from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock
from uuid import uuid4

import pytest

from tests.census.adapters.d04_callables import callable_case
from tests.census.adapters.d04_sweep import _export
from tests.census.adapters.d04_world import seed_world
from tests.census.round11_r5_world_census_D04 import freeze
from tests.census.scenarios_census_D04 import EDGE, key


def recovery_rows(stage, *, archive_expires_at, object_expires_at, terminal=True):
    from apps.backup.models import BackupArchive, RestoreOperation, RestoreRollbackObject

    prefix = f"d04/{uuid4().hex}"
    archive = BackupArchive.objects.create(scope="deployment", status="available",
                                           object_key=f"{prefix}/archive", expires_at=archive_expires_at,
                                           completed_at=archive_expires_at - timedelta(days=30))
    restore = RestoreOperation.objects.create(archive=archive, kind=RestoreOperation.Kind.ROLLBACK_IN_PLACE,
                                              stage=stage, completed_at=object_expires_at - timedelta(days=1) if terminal else None)
    return RestoreRollbackObject.objects.create(restore=restore, bucket_kind="private",
                                                source_key=f"{prefix}/source", copy_key=f"{prefix}/rollback",
                                                expires_at=object_expires_at)


def prunable(invoke, case, patch):
    from apps.backup.models import BackupArchive, RestoreOperation

    end = case.bounds[1]
    held = recovery_rows("rolling_back", archive_expires_at=end - EDGE, object_expires_at=end, terminal=False)
    # The newest good archive of a scope never expires (commit c08e44f14), so the archive under test gets a newer one.
    BackupArchive.objects.create(scope="deployment", status="available", object_key=f"d04/{uuid4()}",
                                 expires_at=end + timedelta(days=400), completed_at=end + timedelta(days=400))
    ready = BackupArchive.objects.create(scope="deployment", status="available", object_key=f"d04/{uuid4()}", expires_at=end,
                                         completed_at=end - timedelta(days=30))
    frozen = BackupArchive.objects.create(scope="deployment", status="running", object_key=f"d04/{uuid4()}", expires_at=end - EDGE)
    for at, expected in ((end - EDGE, set()), (end, {ready.pk}), (end + EDGE, {ready.pk})):
        freeze(patch, at)
        assert set(invoke().values_list("pk", flat=True)) == expected
    assert held.restore.stage == RestoreOperation.Stage.ROLLING_BACK
    assert BackupArchive.objects.filter(pk=frozen.pk, status="running").exists()


def moves(invoke, case, patch):
    """A move that still runs holds its lease; from the instant the lease ends nothing waits for it."""
    from apps.tenant_migration.models_source_gate import SourceMigrationGate as Gate

    world, end = seed_world(case.now), case.bounds[1]
    Gate.objects.update_or_create(makerspace=world.space, defaults={
        "state": "quiesced", "purpose": "migration", "owner_id": Gate.new_owner_id(),
        "heartbeat_at": end - timedelta(minutes=5), "lease_expires_at": end})
    for at, runs in ((end - EDGE, True), (end, False), (end + EDGE, False)):
        freeze(patch, at)
        assert invoke().filter(makerspace=world.space).exists() is runs


def rollback(invoke, case, patch, *, single):
    from django.conf import settings

    from apps.backup import object_restore, object_restore_cleanup, storage
    from apps.backup.models import DeploymentRecoveryState, RestoreRollbackObject

    DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": "normal", "active_restore": None})
    patch.setattr(object_restore_cleanup, "deployment_operation_lock", lambda **kwargs: nullcontext())
    client = Mock()
    delete = Mock()
    patch.setattr(storage, "client", lambda: client)
    patch.setattr(object_restore, "delete_all_versions", delete)
    end = case.bounds[1]
    row = recovery_rows("completed", archive_expires_at=end + timedelta(days=1), object_expires_at=end)
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        if at > end:
            row = recovery_rows("completed", archive_expires_at=end + timedelta(days=1), object_expires_at=end)
        freeze(patch, at)
        delete.reset_mock()
        if single:
            assert invoke(row.pk, None, guard=None, scheduled=True) is due
        else:
            assert invoke() == int(due)
        assert RestoreRollbackObject.objects.filter(pk=row.pk).exists() is (not due)
        if due:
            delete.assert_called_once_with(client, bucket=settings.AWS_STORAGE_BUCKET_NAME, key=row.copy_key)
        else:
            delete.assert_not_called()


def read_expired(invoke, case, patch):
    from apps.backup.legacy_evidence_facts import _PHOTOS, _RETENTION

    end = case.bounds[1]
    for at in (end - EDGE, end, end + EDGE):
        head = f"COPY public.{_RETENTION} (evidence_id, status, object_expired_at, expired_size_bytes) FROM stdin;\n"
        photos = f"COPY public.{_PHOTOS} (id, object_key, makerspace_id) FROM stdin;\n4\tevidence/d04\t3\n\\.\n"

        def sql(stamp):
            return BytesIO((head + f"4\texpired\t{stamp}\t5\n\\.\n" + photos).encode())

        result, = invoke(sql(at.isoformat()))
        assert (result["object_expired_at"], result["expired_size_bytes"], result["makerspace_id"], result["key"]) == (
            at.isoformat(), 5, 3, "evidence/d04")
        with pytest.raises(ValueError, match="invalid expiry row"):
            invoke(sql(at.replace(tzinfo=None).isoformat()))


def extract_expired(invoke, case, patch):
    from apps.backup import legacy_evidence_facts as module
    from apps.backup.import_preflight import ImportPreflightError

    def decode(sql):
        def restore(arguments, *, stdin, stdout, stderr, check, timeout):
            assert arguments == ["pg_restore", "--data-only", "--schema=public", f"--table={module._RETENTION}",
                                 f"--table={module._PHOTOS}", "--file=-"]
            assert stdin.read() == b"proof dump"
            assert check and timeout == 3600
            stdout.write(sql)

        patch.setattr(module, "run", restore)
        return invoke(BytesIO(b"proof dump"))

    for at in (case.bounds[1] - EDGE, case.bounds[1], case.bounds[1] + EDGE):
        columns = "evidence_id, status, object_expired_at, expired_size_bytes"
        facts = f"COPY public.{module._RETENTION} ({columns}) FROM stdin;\n4\texpired\t{at.isoformat()}\t5\n\\.\n"
        photos = f"COPY public.{module._PHOTOS} (id, object_key, makerspace_id) FROM stdin;\n4\tevidence/d04\t3\n\\.\n"
        result, = decode((facts + photos).encode())
        assert result["object_expired_at"] == at.isoformat()
    with pytest.raises(ImportPreflightError) as refused:
        decode(b"missing COPY")
    assert refused.value.reason == "component_policy"


def purge_export(invoke, case, patch):
    from apps.data_export import storage
    from apps.data_export.models import DataExportJob

    world, end = seed_world(case.now), case.bounds[1]
    patch.setattr(storage, "export_object_lock", lambda key, **kwargs: nullcontext(True))
    delete = Mock(return_value=True)
    patch.setattr(storage, "delete_object", delete)
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        row = _export(world, {}, end)
        delete.reset_mock()
        assert invoke(row, at) is due
        assert DataExportJob.objects.filter(pk=row.pk).exists() is (not due)
        if due:
            delete.assert_called_once_with(row.object_key)
        else:
            delete.assert_not_called()


def recover_export(invoke, case, patch):
    from apps.data_export.models import DataExportJob

    world, end = seed_world(case.now), case.bounds[1]
    for at, due in ((end - EDGE, False), (end, True), (end + EDGE, True)):
        row = _export(world, {}, end + timedelta(days=1))
        DataExportJob.objects.filter(pk=row.pk).update(status="running", started_at=end - timedelta(minutes=30), deadline_at=end)
        freeze(patch, at)
        assert invoke(DataExportJob.objects.filter(makerspace=world.space), row.pk) is due
        row.refresh_from_db()
        assert (row.status, row.failure_code) == (("failed", "deadline_exceeded") if due else ("running", ""))


CASES = {
    key(module, operation): callable_case(key(module, operation), exercise)
    for module, operation, exercise in (
        ("backup.services_access", "_prunable_archives", prunable),
        ("backup.services_access", "running_moves", moves),
        ("backup.object_restore_cleanup", "cleanup_expired_rollback_objects",
         lambda invoke, case, patch: rollback(invoke, case, patch, single=False)),
        ("backup.object_restore_cleanup", "_clean_row", lambda invoke, case, patch: rollback(invoke, case, patch, single=True)),
        ("backup.legacy_evidence_facts", "_read_expired_evidence", read_expired),
        ("backup.legacy_evidence_facts", "_expired_evidence", extract_expired),
        ("data_export.tasks", "_purge_expired_job", purge_export),
        ("data_export.tasks", "recover_expired_job", recover_export),
    )
}
DATABASE_CASES = set(CASES) - {key("backup.legacy_evidence_facts", name) for name in ("_read_expired_evidence", "_expired_evidence")}
