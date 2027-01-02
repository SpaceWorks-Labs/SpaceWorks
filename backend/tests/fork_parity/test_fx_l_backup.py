"""Restore, backup and export regressions from the fork's operations audit."""

from datetime import timedelta
import hashlib
from io import BytesIO, StringIO
from pathlib import Path
import os
import subprocess
import tempfile
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import DatabaseError, connection
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.audit import services as audit
from apps.audit.models import AuditLog
from apps.backup import object_restore, reconciliation, storage as backup_storage
from apps.backup.management.commands.backup_control import Command
from apps.backup.models import BackupArchive, BackupArtifactLedger, DeploymentRecoveryState, RestoreOperation
from apps.backup.operation_lock import deployment_operation_lock
from apps.backup.restore_control_records import export_control_record, rehydrate_control_record
from apps.backup.restore_services import enter_quiescence, record_restore_diff
from apps.backup.services_access import issue_download_token, purge_expired_archives
from apps.data_export import services, storage, tasks
from apps.data_export.models import DataExportJob
from apps.data_export.runner import ExportDeadlineExceeded, ExportIntegrityError
from apps.makerspaces import limits
from apps.tenant_migration.task_gate import TenantGateTask
from tests.accounts.account_factories import make_staff
from tests.accounts.reauth_helpers import force_recent_authenticate
from tests.backup.import_preflight_test_support import SOURCE_HASH, make_import_fixture
from tests.backup.test_archive_manifest_v3 import _permit_remaining_preflight
from tests.backup.test_promotion_e5 import _prepared
from tests.data_export.test_api import client_for, download_path, list_url
from tests.tenant_migration.source_gate_helpers import close_gate, make_actor, make_space

pytestmark = pytest.mark.django_db(transaction=True)
ROOT = Path(__file__).resolve().parents[3]


def _archive(scope="deployment", **kwargs):
    archive_id = uuid4()
    return BackupArchive.objects.create(
        id=archive_id, scope=scope,
        object_key=f"backup-archives/{scope}/{archive_id}.tar.age", **kwargs,
    )


def _restore(archive, **kwargs):
    return RestoreOperation.objects.create(archive=archive, kind="rollback_in_place", **kwargs)


def _audit(action, target):
    return AuditLog.objects.filter(action=action, target_id=str(target.pk))


def test_restore_decision_is_immutable_and_the_same_decision_is_idempotent():
    actor = make_actor()
    restore = _restore(_archive(), stage="preflight", requested_by=actor)
    enter_quiescence(restore.pk)
    record_restore_diff(restore.pk, {"tables": [], "recorded": 19})
    client = APIClient()
    force_recent_authenticate(client, user=actor)  # proceed/reset are behind the recovery step-up
    path = reverse("admin-restore-decision", args=[restore.pk])

    for _ in range(2):
        response = client.post(path, {"decision": "proceed"}, format="json")
        assert (response.status_code, response.data["decision"]) == (200, "proceed")
    response = client.post(path, {"decision": "reset"}, format="json")
    assert (response.status_code, response.data["code"]) == (400, "restore_decision_recorded")

    record_restore_diff(restore.pk, {"tables": [], "recorded": 99})
    restore.refresh_from_db()
    assert (restore.decision, restore.restore_diff) == ("proceed", {"tables": [], "recorded": 19})
    event = _audit("backup.restore_decided", restore).get()
    assert (event.meta["before"], event.meta["after"]) == ("pending", "proceed")
    stage = _audit("backup.restore_stage_changed", restore).get()
    assert stage.meta == {"before": "preflight", "after": "quiesced"}


def test_backup_settings_audit_contains_the_serialized_delta_and_omits_noop():
    actor = make_actor()
    client = APIClient()
    force_recent_authenticate(client, actor)  # a settings change needs a fresh proof (decision 2159)
    path = reverse("admin-platform-backup-settings")
    response = client.get(path)
    assert response.status_code == 200
    previous = response.data["retention_days"]
    requested = 10 if previous != 10 else 11
    for _ in range(2):
        response = client.patch(path, {"retention_days": requested}, format="json")
        assert (response.status_code, response.data["retention_days"]) == (200, requested)
    entry = AuditLog.objects.get(action="backup.settings_updated", actor=actor)
    assert entry.meta == {"before": {"retention_days": previous}, "after": {"retention_days": requested}}


def test_reconciler_defers_without_probing_storage_while_producer_holds_lock(monkeypatch, settings, tmp_path):
    settings.BACKUP_OPS_DIR = tmp_path / "ops" / "work"
    _, _, archive, ledger, _, _ = _prepared(tmp_path)
    calls = []
    monkeypatch.setattr(backup_storage, "object_exists", lambda key: calls.append(key) or False)
    monkeypatch.setattr(backup_storage, "delete_archive", lambda key: True)
    monkeypatch.setattr(backup_storage, "delete_archive_prefix", lambda key: True)

    with deployment_operation_lock():
        assert reconciliation.reconcile_artifact_uploads() == 0
        ledger.refresh_from_db()
        assert ledger.state == BackupArtifactLedger.State.PENDING
        assert calls == []
    assert reconciliation.reconcile_artifact_uploads() == 1
    archive.refresh_from_db()
    assert archive.status == BackupArchive.Status.FAILED
    assert calls == [ledger.final_locator, ledger.staging_locator]


def test_archive_retention_skips_a_requested_restore_and_prunes_once_after_abort(monkeypatch):
    archive = _archive(status="available", completed_at=timezone.now() - timedelta(days=8),
                       expires_at=timezone.now() - timedelta(seconds=1), size_bytes=52)
    _archive(status="available", completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=1))
    restore = _restore(archive)
    deletions = []
    monkeypatch.setattr(backup_storage, "stream_verify", lambda key, **expected: None)
    monkeypatch.setattr(backup_storage, "delete_archive", lambda key: deletions.append(key) or True)
    monkeypatch.setattr(backup_storage, "delete_archive_prefix", lambda key: True)

    assert purge_expired_archives() == 0
    assert deletions == []
    RestoreOperation.objects.filter(pk=restore.pk).update(stage="aborted")
    assert purge_expired_archives() == 1
    assert purge_expired_archives() == 0
    archive.refresh_from_db()
    assert (archive.status, archive.size_bytes, deletions.count(archive.object_key)) == ("expired", 0, 1)
    event = _audit("backup.archive_pruned", archive).get()
    assert (event.meta["size_bytes_before"], event.meta["size_bytes_after"]) == (52, 0)


def test_archive_prune_skips_an_archive_claimed_by_another_connection(monkeypatch):
    import psycopg2
    from contextlib import closing

    archive = _archive(status="available", completed_at=timezone.now() - timedelta(days=8),
                       expires_at=timezone.now() - timedelta(seconds=1))
    _archive(status="available", completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=1))
    deleted = []
    monkeypatch.setattr(backup_storage, "stream_verify", lambda key, **expected: None)
    monkeypatch.setattr(backup_storage, "delete_archive", lambda key: deleted.append(key) or True)
    monkeypatch.setattr(backup_storage, "delete_archive_prefix", lambda key: True)
    with closing(psycopg2.connect(**connection.get_connection_params())) as claimant, claimant.cursor() as cursor:
        cursor.execute("SELECT id FROM backup_backuparchive WHERE id=%s FOR UPDATE", [str(archive.pk)])
        assert purge_expired_archives() == 0
        assert deleted == []
    assert purge_expired_archives() == 1
    assert purge_expired_archives() == 0
    assert deleted.count(archive.object_key) == 1
    assert _audit("backup.archive_pruned", archive).count() == 1


def test_archive_lists_show_in_progress_jobs_in_the_requested_scope():
    actor = make_actor()
    space = make_space("fx-l-list")
    other = make_space("fx-l-other")
    wanted = [_archive("makerspace", makerspace=space, status=status)
              for status in ("pending", "running", "promoting")]
    _archive("makerspace", makerspace=other)
    deployment = _archive()
    client = client_for(actor)

    response = client.get(reverse("admin-makerspace-backups", args=[space.pk]))
    assert response.status_code == 200
    assert {item["id"]: item["status"] for item in response.data} == {str(row.pk): row.status for row in wanted}
    response = client.get(reverse("admin-deployment-backups"))
    assert response.status_code == 200
    assert [(item["id"], item["status"]) for item in response.data] == [(str(deployment.pk), "pending")]


@pytest.mark.parametrize("mode", ["quiesced", "quarantined", "target_import", "unknown", None, "unreadable"])
def test_task_admission_refuses_before_resolving_job_identity(mode, monkeypatch):
    from apps.tenant_migration import task_gate

    if mode is None:
        DeploymentRecoveryState.objects.filter(pk=1).delete()
    elif mode != "unreadable":
        DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={"mode": mode})
    effects = []
    monkeypatch.setattr(TenantGateTask, "_dispatch", lambda *args: effects.append(args))

    def execute(query, sql, params, many, context):
        if mode == "unreadable":
            raise DatabaseError("private driver text")
        return query(sql, params, many, context)

    with connection.execute_wrapper(execute), pytest.raises(task_gate.DeploymentRecoveryTaskBlocked) as error:
        TenantGateTask()(7001)
    assert "private driver text" not in str(error.value)
    assert effects == []


def _selected_restore(tmp_path):
    fixture = make_import_fixture(tmp_path, restore_facts={"objects": [], "settings": {}})
    archive_id = fixture.manifest["archive_id"]
    archive = BackupArchive.objects.create(
        id=archive_id, scope="deployment", status="available", age_encrypted=True,
        object_key=f"backup-archives/deployment/{archive_id}.tar.age",
        archive_sha256=fixture.expected_sha256, size_bytes=fixture.encrypted.stat().st_size,
        completed_at=timezone.now(), expires_at=timezone.now() + timedelta(days=1), manifest=fixture.manifest,
    )
    return fixture, _restore(archive, stage="claimed", decision="proceed")


@pytest.mark.parametrize("mutation,reason", [
    ("missing_signature", "manifest_signature"),
    ("altered_dump", "component_digest"),
    ("mutated_facts", "component_policy"),
    ("downgrade", "format_unsupported"),
])
def test_preflight_refuses_untrusted_inputs_before_a_restore_advances(tmp_path, mutation, reason):
    fixture, restore = _selected_restore(tmp_path)
    if mutation == "missing_signature":
        fixture.manifest.pop("archive_signature")
    elif mutation == "altered_dump":
        fixture.members["database.dump"] = b"changed dump"
    elif mutation == "mutated_facts":
        fixture.members["restore-facts.json"] = b'{"objects":[],"settings":{"injected":true}}'
    else:
        fixture.manifest["format"] = "spaceworks-phase5a-v1"
    fixture.write(sign=False)

    with pytest.raises(CommandError, match=rf"\[{reason}\]"):
        call_command("backup_control", "preflight", str(restore.pk),
                     "--encrypted-file", str(fixture.encrypted), "--decrypted-bundle", str(fixture.bundle))
    restore.refresh_from_db()
    assert restore.stage == "claimed"


def test_signed_preflight_works_directly_on_tar_before_extraction(tmp_path, monkeypatch, settings):
    fixture, restore = _selected_restore(tmp_path)
    _permit_remaining_preflight(monkeypatch, settings, tmp_path)
    monkeypatch.setattr(Command, "_build_info", staticmethod(lambda: {"source_hash": SOURCE_HASH}))
    output = StringIO()
    call_command("backup_control", "preflight", str(restore.pk),
                 "--encrypted-file", str(fixture.encrypted), "--decrypted-bundle", str(fixture.bundle), stdout=output)
    assert output.getvalue().strip() == "preflight-ok"
    restore.refresh_from_db()
    assert restore.stage == "preflight"
    assert not (fixture.root / "objects").exists()


@pytest.mark.parametrize("digest", ["", "A" * 64])
def test_restore_export_refuses_missing_or_malformed_digest_before_storage(tmp_path, monkeypatch, digest):
    restore = _restore(_archive(archive_sha256=digest))
    monkeypatch.setattr(backup_storage, "open_archive", lambda key: pytest.fail("archive was opened"))
    target = tmp_path / "archive.age"
    with pytest.raises(CommandError, match="SHA-256 is missing or invalid"):
        call_command("backup_control", "export-archive", str(restore.pk), "--output", str(target))
    assert not target.exists()


def test_rehydration_reinstates_the_selected_archive_locator_and_digest(tmp_path, monkeypatch):
    fixture, restore = _selected_restore(tmp_path)
    archive = restore.archive
    restore_id, archive_id = restore.pk, archive.pk
    output = export_control_record(restore_id, tmp_path / "control.json")
    expected = (archive.object_key, archive.archive_sha256, archive.size_bytes, archive.completed_at, archive.expires_at)
    options = {"archive_id": str(archive_id), "kind": "rollback_in_place", "control_record": output,
               "manifest": fixture.manifest_file}
    monkeypatch.setattr(backup_storage, "delete_archive_prefix", lambda key: True)

    with pytest.raises(CommandError, match="does not match the restore control record"):
        rehydrate_control_record(restore_id, {**options, "archive_id": str(uuid4())})
    assert RestoreOperation.objects.get(pk=restore_id).stage == "claimed"

    restore.delete()
    archive.delete()
    BackupArchive.objects.create(id=archive_id, scope="deployment", status="running",
                                 object_key="backup-archives/deployment/source-locator.tar.age")
    rehydrate_control_record(restore_id, options)
    archive = BackupArchive.objects.get(pk=archive_id)
    assert (archive.object_key, archive.archive_sha256, archive.size_bytes, archive.completed_at, archive.expires_at) == expected
    monkeypatch.setattr(backup_storage, "open_archive", lambda key: BytesIO(fixture.encrypted.read_bytes()))
    exported = tmp_path / "exported.tar.age"
    call_command("backup_control", "export-archive", str(restore_id), "--output", str(exported), stdout=StringIO())
    assert exported.read_bytes() == fixture.encrypted.read_bytes()


@pytest.mark.parametrize("fault", ["bytes", "size", "metadata", "type", "header"])
def test_replacement_is_read_back_and_compared_to_signed_facts(tmp_path, monkeypatch, fault):
    from types import SimpleNamespace

    source = tmp_path / "evidence.jpg"
    source.write_bytes(b"jpg")
    item = {"bucket_kind": "private", "key": "evidence.jpg", "size": 3,
            "sha256": hashlib.sha256(b"jpg").hexdigest(), "metadata": {"purpose": "issue"},
            "content_type": "image/jpeg", "headers": {"CacheControl": "private"}}
    response = {
        "Body": BytesIO(b"bad" if fault == "bytes" else b"jpg"),
        "ContentLength": 7 if fault == "size" else 3,
        "Metadata": {} if fault == "metadata" else {"purpose": "issue"},
        "ContentType": "text/plain" if fault == "type" else "image/jpeg",
        "CacheControl": "public" if fault == "header" else "private",
    }
    client = SimpleNamespace(upload_fileobj=lambda *args, **kwargs: None,
                             get_object=lambda **kwargs: response)
    monkeypatch.setattr(backup_storage, "client", lambda: client)
    with pytest.raises(object_restore.ObjectRestoreError, match="readback differs"):
        object_restore._upload_replacement(item, source)
    assert response["Body"].closed


def test_host_validates_before_extraction_and_purges_before_quarantine():
    script = ROOT / "scripts" / "restore.sh"
    if not script.exists():
        pytest.skip("Host scripts are absent from the backend test image.")
    source = script.read_text(encoding="utf-8")
    assert source.index('preflight_result="$(restore_preflight') < source.index("bundle.extractall")
    assert source.index('control purge-broker "$RESTORE_ID"') < source.index('control quarantine "$RESTORE_ID"')
    assert '"$quarantined" == 0' in source and "quarantined=1" in source


def test_restore_broker_purge_removes_ready_and_unacked_messages_for_its_queues(monkeypatch, settings):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from kombu.utils.json import dumps

    from apps.backup import quiescence

    settings.CELERY_TASK_ALWAYS_EAGER = False
    operations = []
    queued = [(b"old", dumps([{}, "", "celery"])), (b"other", dumps([{}, "", "other-app"]))]
    pipe = SimpleNamespace(
        hdel=lambda key, tag: operations.append(("hdel", key, tag)),
        zrem=lambda key, tag: operations.append(("zrem", key, tag)),
        execute=lambda: None,
    )
    redis = SimpleNamespace(hscan_iter=lambda name: iter(queued), pipeline=lambda: nullcontext(pipe))
    channel = SimpleNamespace(
        conn_or_acquire=lambda: nullcontext(redis), unacked_key="unacked", unacked_index_key="unacked_index",
        queue_purge=lambda *, queue: operations.append(("purge", queue)),
    )
    connection = SimpleNamespace(transport=SimpleNamespace(driver_type="redis"), default_channel=channel)
    queue = SimpleNamespace(exchange=SimpleNamespace(name="celery"), routing_key="celery")
    monkeypatch.setattr(quiescence, "current_app", SimpleNamespace(
        amqp=SimpleNamespace(queues={"celery": queue}), connection_for_write=lambda: nullcontext(connection),
    ))
    quiescence.purge_restore_broker()
    assert operations == [("hdel", "unacked", b"old"), ("zrem", "unacked_index", b"old"), ("purge", "celery")]


@pytest.mark.skipif(os.name != "posix" or getattr(os, "geteuid", lambda: -1)() != 0, reason="requires a root Linux host")
def test_root_refuses_to_source_a_nonroot_restore_helper():
    script = ROOT / "scripts" / "restore.sh"
    if not script.exists():
        pytest.skip("Host scripts are absent from the backend test image.")
    with tempfile.TemporaryDirectory(dir="/root") as folder:
        root = Path(folder)
        scripts = root / "scripts"
        (scripts / "installer").mkdir(parents=True)
        (scripts / "restore.sh").write_bytes(script.read_bytes())
        helper = scripts / "installer" / "restore-owner.sh"
        marker = root / "helper-ran"
        helper.write_text(f'touch "{marker}"\n', encoding="utf-8")
        os.chown(helper, 65534, 65534)
        result = subprocess.run(["bash", str(scripts / "restore.sh")], cwd=root,
                                capture_output=True, timeout=10, check=False)
        assert result.returncode == 64
        assert not marker.exists()


def _export(actor, space, **kwargs):
    return DataExportJob.objects.create(
        makerspace=space, requested_by=actor, object_key=f"data-exports/{space.pk}/{uuid4()}.zip",
        expires_at=kwargs.pop("expires_at", timezone.now() + timedelta(days=1)), **kwargs,
    )


@pytest.mark.parametrize("worker_state", ["pending", "running", "available"])
def test_ambiguous_export_dispatch_retires_only_pending_jobs(monkeypatch, worker_state):
    space = make_space("fx-l-broker")
    actor = make_staff(space, username="fx-l-broker")
    monkeypatch.setattr(storage, "delete_object", lambda key: pytest.fail("dispatch deleted an object"))

    def failed_dispatch(_task, job_id):
        if worker_state != "pending":
            assert services._claim_job(job_id).status == "running"
        if worker_state == "available":
            services._finalize_job(job_id, {
                "snapshot_at": timezone.now().isoformat(), "row_counts": {}, "total_rows": 0,
            }, 5)
        raise RuntimeError("amqp://username:private-password@broker")

    monkeypatch.setattr("apps.data_export.views.dispatch", failed_dispatch)
    response = client_for(actor).post(list_url(space), {"fidelity": "REDACTED"}, format="json")
    assert (response.status_code, response.data["code"]) == (503, "export_dispatch_unavailable")
    assert "private-password" not in response.content.decode()
    job = DataExportJob.objects.get(pk=response.data["job_id"])
    assert (job.status, job.failure_code) == (
        ("failed", "internal_error") if worker_state == "pending" else (worker_state, "")
    )
    assert _audit("data_export.failed", job).count() == int(worker_state == "pending")
    assert limits._data_exports(space) == int(worker_state == "running")
    assert job.accounted_size_bytes == (5 if worker_state == "available" else 0)


def test_failed_portable_dispatch_cannot_retire_a_running_worker(monkeypatch):
    space, actor = make_space("fx-l-portable"), make_actor("fx-l-portable")
    pending = _export(actor, space, fidelity="PORTABLE")
    DataExportJob.objects.filter(pk=pending.pk).update(status="running")
    monkeypatch.setattr(storage, "delete_object", lambda key: pytest.fail("dispatch deleted an object"))
    assert not services._fail_job(pending, DataExportJob.FailureCode.INTERNAL_ERROR, "broker unavailable")
    pending.refresh_from_db()
    assert (pending.status, pending.failure_code) == ("running", "")
    assert not _audit("data_export.failed", pending).exists()


@pytest.mark.parametrize("redelivery", [False, True])
def test_stale_export_is_recovered_before_retention_expires(monkeypatch, redelivery):
    space, actor = make_space("fx-l-deadline"), make_actor()
    job = _export(actor, space, status="running", deadline_at=timezone.now() - timedelta(seconds=1))
    deleted = []
    monkeypatch.setattr(storage, "delete_object", lambda key: deleted.append(key) or True)
    monkeypatch.setattr(services, "build_archive", lambda *_: pytest.fail("redelivery started another export"))
    recover = (lambda: services.run_export_job(job.pk)) if redelivery else tasks.purge_expired_exports_task.run
    recover()
    recover()
    job.refresh_from_db()
    assert (job.status, job.failure_code) == ("failed", "deadline_exceeded")
    assert limits._data_exports(space) == 0
    assert _audit("data_export.failed", job).count() == 1
    assert deleted == [job.object_key]


def test_retention_leaves_a_running_export_with_a_live_deadline(monkeypatch):
    space, actor = make_space("fx-l-live"), make_actor()
    job = _export(actor, space, status="running", deadline_at=timezone.now() + timedelta(hours=1),
                  expires_at=timezone.now() - timedelta(seconds=1))
    monkeypatch.setattr(storage, "delete_object", lambda key: pytest.fail("live upload was deleted"))
    assert tasks.purge_expired_exports_task.run() == {"deleted": 0, "skipped": 0}
    job.refresh_from_db()
    assert (job.status, job.failure_code) == ("running", "")


def test_export_failed_purge_retries_bytes_and_releases_charge_once(monkeypatch):
    space, actor = make_space("fx-l-purge"), make_actor()
    job = _export(actor, space, status="available", accounted_size_bytes=321,
                  expires_at=timezone.now() - timedelta(seconds=1))
    limits.add_storage(space, 358)
    outcomes = iter((False, True))
    calls = []
    monkeypatch.setattr(storage, "delete_object", lambda key: calls.append(key) or next(outcomes))
    with storage.export_object_lock(job.object_key) as acquired:
        assert acquired
        assert tasks.purge_expired_exports_task.run()["deleted"] == 0
        assert calls == []
    assert tasks.purge_expired_exports_task.run()["deleted"] == 0
    space.refresh_from_db()
    assert space.storage_bytes_used == 358
    assert DataExportJob.objects.get(pk=job.pk).object_key == job.object_key
    assert tasks.purge_expired_exports_task.run()["deleted"] == 1
    assert tasks.purge_expired_exports_task.run()["deleted"] == 0
    space.refresh_from_db()
    assert (space.storage_bytes_used, calls) == (37, [job.object_key, job.object_key])
    assert _audit("data_export.expired", job).get().meta == {
        "status": "available", "storage_bytes_before": 358,
        "storage_bytes_after": 37, "storage_bytes_released": 321,
    }


def test_late_finalize_cannot_delete_a_completed_archive(monkeypatch):
    space, actor = make_space("fx-l-finalize"), make_actor()
    job = _export(actor, space, status="running", deadline_at=timezone.now() + timedelta(hours=1))
    manifest = {"snapshot_at": timezone.now().isoformat(), "row_counts": {}, "total_rows": 0}
    services._finalize_job(job.pk, manifest, 31)
    monkeypatch.setattr(storage, "delete_object", lambda key: pytest.fail("the completed export was deleted"))
    with pytest.raises(ExportIntegrityError, match="changed state"):
        services._finalize_job(job.pk, manifest, 99)
    job.refresh_from_db()
    space.refresh_from_db()
    assert (job.status, job.accounted_size_bytes, space.storage_bytes_used) == ("available", 31, 31)
    assert _audit("data_export.completed", job).count() == 1


@pytest.mark.parametrize("status,error", [("running", ExportDeadlineExceeded), ("failed", ExportIntegrityError)])
def test_upload_refuses_stale_worker_before_sending_bytes(tmp_path, monkeypatch, status, error):
    space, actor = make_space("fx-l-upload"), make_actor()
    job = _export(actor, space, status=status, deadline_at=timezone.now() - timedelta(seconds=1))
    monkeypatch.setattr(storage, "_upload_archive_bytes", lambda *_: pytest.fail("invalid upload was sent"))
    with pytest.raises(error):
        storage.upload_archive(job.object_key, tmp_path / "unused")


@pytest.mark.parametrize("is_backup", [False, True])
def test_download_storage_open_failure_leaves_the_same_token_usable(monkeypatch, is_backup):
    space, actor = make_space("fx-l-download"), make_actor()
    if is_backup:
        job = _archive("makerspace", makerspace=space, status="available",
                       expires_at=timezone.now() + timedelta(days=1))
        token, _ = issue_download_token(job, actor)
        path = reverse("backup-archive-download", args=[job.pk, token])
        store, error, failure_status, code = backup_storage, backup_storage.BackupStorageError, 404, "not_found"
    else:
        # A redacted export is fetched by a whole-space role; a superadmin would need an open access window.
        actor = make_staff(space, username="fx-l-download-manager")
        job = _export(actor, space, status="available")
        token, _ = services.issue_download_token(job, actor)
        path = download_path(job, token)
        store, error, failure_status, code = storage, storage.ExportStorageError, 503, "storage_unavailable"

    def unavailable(key):
        raise error("storage down")

    class Body(BytesIO):
        def iter_chunks(self):
            yield self.read()

    event_prefix = "backup" if is_backup else "data_export"
    monkeypatch.setattr(store, "open_archive", unavailable)
    client = APIClient()
    response = client.get(path)
    assert (response.status_code, response.data["code"]) == (failure_status, code)
    job.refresh_from_db()
    assert job.download_token_consumed_at is None
    assert _audit(f"{event_prefix}.download_open_failed", job).count() == 1
    monkeypatch.setattr(store, "open_archive", lambda key: Body(b"archive"))
    success = client.get(path)
    assert success.status_code == 200
    assert b"".join(success.streaming_content) == b"archive"
    response = client.get(path)
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    assert _audit(f"{event_prefix}.downloaded", job).get().actor_id is None


@pytest.mark.parametrize("is_backup", [False, True])
def test_valid_bearer_respects_the_source_freeze_before_opening_storage(monkeypatch, is_backup):
    space, actor = make_space("fx-l-gated-download"), make_actor()
    if is_backup:
        job = _archive("makerspace", makerspace=space, status="available",
                       expires_at=timezone.now() + timedelta(days=1))
        token, _ = issue_download_token(job, actor)
        valid, invalid = [reverse("backup-archive-download", args=[job.pk, raw]) for raw in (token, "wrong")]
        store = backup_storage
    else:
        job = _export(actor, space, status="available")
        token, _ = services.issue_download_token(job, actor)
        valid, invalid = [download_path(job, raw) for raw in (token, "wrong")]
        store = storage
    close_gate(space, actor)
    monkeypatch.setattr(store, "open_archive", lambda key: pytest.fail("a frozen download reached storage"))
    client = APIClient()
    response = client.get(invalid)
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    response = client.get(valid)
    assert (response.status_code, response.json()["code"]) == (423, "tenant_migration_quiesced")
    job.refresh_from_db()
    assert job.download_token_consumed_at is None


def test_export_bearer_ends_at_retention_even_if_a_legacy_ttl_is_longer(monkeypatch, settings):
    settings.DATA_EXPORT_DOWNLOAD_TTL_SECONDS = 600
    space, actor = make_space("fx-l-expiry"), make_actor()
    job = _export(actor, space, status="available", expires_at=timezone.now() + timedelta(minutes=1))
    token, expiry = services.issue_download_token(job, actor)
    assert expiry == job.expires_at
    DataExportJob.objects.filter(pk=job.pk).update(
        expires_at=timezone.now() - timedelta(seconds=1),
        download_token_expires_at=timezone.now() + timedelta(minutes=5),
    )
    monkeypatch.setattr(storage, "open_archive", lambda key: pytest.fail("an expired export reached storage"))
    response = APIClient().get(download_path(job, token))
    assert (response.status_code, response.data["code"]) == (404, "not_found")
    job.refresh_from_db()
    assert job.download_token_consumed_at is None


def test_strict_audit_mac_verification_refuses_unattested_history(settings):
    from apps.audit.keys import provision_audit_mac_key

    master_key = settings.AUDIT_MAC_MASTER_KEY
    settings.AUDIT_MAC_MASTER_KEY = ""
    space = make_space("fx-l-historical-audit")
    event = audit.record(None, "backup.settings_updated", makerspace=space)
    assert event.row_mac is None
    settings.AUDIT_MAC_MASTER_KEY = master_key
    provision_audit_mac_key(space.pk)
    options = {"start_id": event.pk, "end_id": event.pk, "stdout": StringIO()}
    call_command("verify_audit_macs", **options)
    assert "unattested=1" in options["stdout"].getvalue().split()
    with pytest.raises(CommandError, match=rf"1 unattested row\(s\), first at id={event.pk}"):
        call_command("verify_audit_macs", require_attested=True, **options)


def test_api_client_retry_with_stale_etag_preserves_original_secret_grace():
    from apps.apiclients.crypto import decrypt_secret
    from apps.apiclients.models import ApiClient

    actor = make_actor()
    space = make_space("fx-l-rotate")
    api_client, original = ApiClient.issue(
        label="Integration", makerspace=space, allowed_origins=["https://integration.example"],
        scopes=["public:read"], created_by=actor,
    )
    client = APIClient()
    force_recent_authenticate(client, actor)
    detail = client.get(reverse("admin-api-client", args=[api_client.pk]))
    assert detail.status_code == 200
    etag = detail["ETag"]
    assert detail.data["rotation_etag"] == etag
    endpoint = reverse("admin-api-client-rotate-secret", args=[api_client.pk])
    rotated = client.post(endpoint, {}, format="json", HTTP_IF_MATCH=etag)
    assert rotated.status_code == 200
    assert rotated["ETag"] != etag
    api_client.refresh_from_db()
    deadline = api_client.previous_secret_valid_until
    retry = client.post(endpoint, {}, format="json", HTTP_IF_MATCH=etag)
    assert (retry.status_code, retry.data["code"]) == (412, "api_client_changed")
    api_client.refresh_from_db()
    assert api_client.get_secret() == rotated.data["client_secret"]
    assert decrypt_secret(api_client.previous_secret_encrypted) == original
    assert api_client.previous_secret_valid_until == deadline
    assert _audit("api_client.secret_rotated", api_client).count() == 1
