"""PostgreSQL regressions for the line-recovery-01 audit."""

from contextlib import nullcontext
from copy import copy
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock
import uuid

import pytest
from django.core.cache import cache
from django.db import connection, transaction
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.audit import services as audit
from apps.backup import (
    archive_reencrypt, object_reference_capture, offsite_client, offsite_retention, offsite_reverify,
    space_archive_keys, space_restore_runner,
)
from apps.backup.managed import staging, writers
from apps.backup.managed.models import ManagedCaptureState, ManagedWriterBoundary
from apps.backup.managed.models_staging import ManagedPresignLease, ManagedStagedObject
from apps.backup.models import (
    BackupArchive, BackupDestination, BackupDestinationUpload, BackupKeyFingerprint,
    MakerspaceRestoreOperation as Op, PlatformBackupSettings, RestoreOperation,
)
from apps.backup.platform_key_rotation import KeyRotationError
from apps.backup.restore_diff import purge_stored_credential_samples
from apps.backup.services_archive_failures import _commit_archive_failed
from apps.backup.services_archives import _commit_archive_available
from apps.tenant_migration.object_storage import TenantObjectStorageError
from tests.return_helpers import make_space

pytestmark = pytest.mark.django_db


def _archive(*, space=None, status="available", **fields):
    return BackupArchive.objects.create(
        scope="makerspace" if space else "deployment", makerspace=space, status=status,
        object_key=f"backup-archives/{uuid.uuid4()}.tar.age",
        expires_at=timezone.now() + timedelta(days=2), **fields,
    )


@pytest.mark.parametrize("status", ["running", "available"])
def test_manual_purge_refuses_an_in_use_archive_before_touching_storage(monkeypatch, status):
    space = make_space("purge-active-restore")
    archive = _archive(space=space, status=status)
    if status == "available":
        Op.objects.create(archive=archive, makerspace=space, stage=Op.Stage.APPLYING)
    delete = Mock()
    monkeypatch.setattr(archive_reencrypt.storage, "delete_archive", delete)
    with pytest.raises(KeyRotationError) as raised:
        archive_reencrypt.purge_archive(archive)
    assert raised.value.status_code == 409
    assert raised.value.code == "archive_in_use"
    archive.refresh_from_db()
    assert archive.status == status
    delete.assert_not_called()


def test_manual_purge_retains_terminal_space_restore_history(monkeypatch):
    space = make_space("purge-restore-history")
    archive = _archive(space=space, staging_object_key="staging/recorded")
    op = Op.objects.create(archive=archive, makerspace=space, stage=Op.Stage.COMPLETED)
    delete = Mock(return_value=True)
    monkeypatch.setattr(archive_reencrypt.storage, "delete_archive", delete)
    monkeypatch.setattr(archive_reencrypt.storage, "delete_archive_prefix", Mock(return_value=True))

    archive_reencrypt.purge_archive(archive)

    archive.refresh_from_db()
    op.refresh_from_db()
    assert archive.status == "expired" and archive.size_bytes == 0
    assert op.archive_id == archive.pk
    delete.assert_any_call("staging/recorded")


def test_requested_reencryption_attempts_healthy_archives_after_five_failures(monkeypatch):
    rows = [SimpleNamespace(pk=uuid.uuid4()) for _ in range(6)]
    settings = PlatformBackupSettings.load()
    PlatformBackupSettings.objects.filter(pk=settings.pk).update(reencrypt_requested_at=timezone.now())
    monkeypatch.setattr(archive_reencrypt, "stale_archives", lambda: rows)
    monkeypatch.setattr(archive_reencrypt, "can_reencrypt", lambda _, *_rest: True)
    reencrypt = Mock(side_effect=[OSError("unavailable")] * 5 + [rows[-1]])
    monkeypatch.setattr(archive_reencrypt, "reencrypt_archive", reencrypt)

    assert archive_reencrypt.run_requested_reencryption(limit=5) == 1
    assert reencrypt.call_args.args == (rows[-1],)
    settings.refresh_from_db()
    assert settings.reencrypt_requested_at is None


def test_writer_record_prune_keeps_uncertain_fresh_and_active_boundaries():
    ManagedCaptureState.objects.get_or_create(pk=1)
    now = timezone.now()
    old = now - timedelta(days=2)
    active = ManagedWriterBoundary.objects.create(generation=1, category="web")
    uncertain = ManagedWriterBoundary.objects.create(generation=1, category="web", finished_at=old, uncertain=True)
    fresh = ManagedWriterBoundary.objects.create(generation=1, category="web", finished_at=now)
    for _ in range(3):
        ManagedWriterBoundary.objects.create(generation=1, category="web", finished_at=old)
    live = ManagedPresignLease.objects.create(generation=1, expires_at=now + timedelta(minutes=5))
    ManagedPresignLease.objects.create(generation=1, expires_at=old)

    assert writers.prune_writer_records(limit=10) == (3, 1)
    assert set(ManagedWriterBoundary.objects.values_list("pk", flat=True)) == {active.pk, uncertain.pk, fresh.pk}
    assert list(ManagedPresignLease.objects.values_list("pk", flat=True)) == [live.pk]


def test_audit_object_capture_filters_on_the_database_json_key():
    audit.record(None, "test.no_object", meta={"info": "unrelated"})
    audit.record(None, "machine.document_added", meta={"object_key": "machine/kept"})
    with CaptureQueriesContext(connection) as queries:
        result = object_reference_capture._audit_meta_references()
    assert [item.object_key for item in result] == ["machine/kept"]
    assert any(" ? " in query["sql"] and "'object_key'" in query["sql"] for query in queries)


def test_newly_expired_staging_object_precedes_retry_receipts(monkeypatch):
    now = timezone.now()
    old = now - timedelta(hours=1)
    for index in range(6):
        ManagedStagedObject.objects.create(
            owner=uuid.uuid4(), label="receipt", object_key=f"staging/receipt-{index}", identity={},
            expires_at=old, deleted_at=old, retry_at=old,
        )
    fresh = ManagedStagedObject.objects.create(
        owner=uuid.uuid4(), label="fresh", object_key="staging/fresh", identity={}, expires_at=old,
    )
    delete = Mock()
    monkeypatch.setattr(staging, "cleanup_client", lambda _: (Mock(), "private", None))
    monkeypatch.setattr("apps.object_storage.delete_all_versions", delete)
    assert staging.cleanup(limit=5) == 5
    assert delete.call_args_list[0].kwargs["key"] == fresh.object_key
    fresh.refresh_from_db()
    assert fresh.deleted_at is not None


def _copy(destination, *, completed_at, verified_at, expires_at, archive_id=None):
    return BackupDestinationUpload.objects.create(
        destination=destination, archive_id_snapshot=archive_id or uuid.uuid4(), scope_snapshot="deployment",
        archive_completed_at_snapshot=completed_at, verified_at=verified_at, verified_size_bytes=4,
        expected_size_bytes=4, expected_sha256="a" * 64, integrity_source="archive_row",
        remote_locator=f"cold/{uuid.uuid4()}", state="bytes_verified",
        expires_at=expires_at, next_attempt_at=completed_at,
    )


def test_offsite_prune_keeps_retired_copies_out_of_the_live_destination_batch(monkeypatch):
    now = timezone.now()
    old = now - timedelta(days=40)
    retired = BackupDestination.objects.create(name="retired-cold", bucket="cold", retired_at=now, enabled=False)
    good = BackupDestination.objects.create(name="healthy-cold", bucket="cold")
    unusable = [_copy(retired, completed_at=old, verified_at=old, expires_at=old) for _ in range(4)]
    expired = _copy(good, completed_at=old, verified_at=old, expires_at=old)
    newest = _copy(good, completed_at=now, verified_at=now, expires_at=old)
    client = Mock()
    delete = Mock()
    monkeypatch.setattr(offsite_client, "destination_client", client)
    monkeypatch.setattr(offsite_client, "delete_remote", delete)

    assert offsite_retention.prune_offsite_copies(limit=3) == 1
    expired.refresh_from_db()
    newest.refresh_from_db()
    assert expired.state == "deleted" and newest.state == "bytes_verified"
    assert BackupDestinationUpload.objects.filter(
        pk__in=[row.pk for row in unusable], state="abandoned", last_error_code="destination_retired",
    ).count() == 3
    client.assert_called_once_with(good)
    delete.assert_called_once_with(client.return_value, good.bucket, expired.remote_locator)


def test_missing_offsite_copy_is_requeued_and_transport_failure_yields_its_slot(monkeypatch):
    now = timezone.now()
    old = now - timedelta(days=40)
    destination = BackupDestination.objects.create(name="reverify-cold", bucket="cold")
    # Only a copy whose primary archive still exists can be pushed again; without one it stays "suspect".
    failed, missing, good = [_copy(destination, completed_at=old, verified_at=old, expires_at=now, archive_id=source)
                             for source in (None, _archive().pk, None)]
    monkeypatch.setattr(offsite_client, "destination_client", Mock())
    monkeypatch.setattr(offsite_client, "read_back", Mock(side_effect=[
        offsite_client.OffsiteDestinationError("read_back_failed"),
        offsite_client.OffsiteDestinationError("s3_NoSuchKey"),
        (4, "a" * 64),
    ]))
    assert offsite_reverify.reverify_offsite_copies(limit=2) == 0
    assert offsite_reverify.reverify_offsite_copies(limit=2) == 1
    for row in (failed, missing, good):
        row.refresh_from_db()
    assert failed.state == "bytes_verified" and failed.last_error_code == "read_back_failed"
    assert missing.state == "pending" and missing.last_error_code == "reverify_s3_NoSuchKey"
    assert missing.verified_at is None
    assert good.state == "bytes_verified" and good.verified_at > old


def test_space_archive_outcomes_preserve_platform_backup_monitoring():
    space = make_space("space-backup-outcome")
    old = timezone.now() - timedelta(days=1)
    settings = PlatformBackupSettings.load()
    PlatformBackupSettings.objects.filter(pk=settings.pk).update(last_success_at=old, last_error="platform failed")
    holder = uuid.uuid4()
    available = _archive(space=space, status="promoting", build_holder=holder)
    broken = _archive(space=space, status="running", build_holder=holder)
    assert _commit_archive_available(available.pk, holder, {}, 1, "a" * 64) is True
    assert _commit_archive_failed(broken.pk, holder, "space failed", expected_status="running")[0] is True
    settings.refresh_from_db()
    assert settings.last_success_at == old
    assert settings.last_error == "platform failed"


def test_sweep_removes_stored_session_samples():
    row = RestoreOperation.objects.create(
        archive=_archive(), kind=RestoreOperation.Kind.ROLLBACK_IN_PLACE, restore_diff={"tables": [{
            "table": "django_session", "live": {"row_count": 1}, "archive": {"row_count": 0},
            "row_diff": {"identity": ["session_key"], "removed_keys": [["test-session-key"]]},
        }]},
    )
    purge_stored_credential_samples()
    row.refresh_from_db()
    assert row.restore_diff["tables"][0]["row_diff"] == {"skipped": "credential_data"}


def test_extract_and_portable_dump_refuse_a_retired_platform_recipient(monkeypatch, settings, tmp_path):
    from apps.backup import space_extract
    from apps.backup.platform_key_rotation import fingerprint_of
    from apps.backup.recipients_bech32 import convert_bits, encode
    from apps.backup.build_errors import BackupBuildError
    from apps.tenant_migration.tenant_dump_recipients import TenantDumpCustodyError, recipient_sets

    settings.BACKUP_AGE_RECIPIENT = encode("age", convert_bits(bytes(32), 8, 5, pad=True))
    settings.TENANT_MIGRATION_AGE_RECIPIENT = encode("age", convert_bits(bytes([1]) * 32, 8, 5, pad=True))
    BackupKeyFingerprint.objects.create(
        kind="platform", fingerprint=fingerprint_of(settings.BACKUP_AGE_RECIPIENT), retired_at=timezone.now(),
    )
    actor = User.objects.create_superuser("retired-extract", password="unused")
    space = make_space("retired-extract")
    (tmp_path / "manifest.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(space_extract, "_validated_source", lambda *_: tmp_path)
    scratch = Mock()
    monkeypatch.setattr(space_extract, "_slice_from_scratch", scratch)

    with pytest.raises(BackupBuildError, match="rotated out"):
        space_extract.extract_space_restore_point(actor, tmp_path, space)
    scratch.assert_not_called()
    capture = SimpleNamespace(tenant_recipients=[{"public_recipient": settings.TENANT_MIGRATION_AGE_RECIPIENT}])
    with pytest.raises(TenantDumpCustodyError, match="rotated out"):
        recipient_sets(capture)


def test_key_job_uses_atomic_admission_even_when_both_readers_see_no_job(monkeypatch):
    actor = User.objects.create_superuser("key-job", password="unused")
    space = make_space("key-job")
    archive = _archive(space=space)
    _archive(space=make_space("key-job-other"))

    def stale(queryset=None):
        assert list(queryset) == [archive]
        return [archive]

    monkeypatch.setattr("apps.backup.platform_key_rotation.stale_archives", stale)
    monkeypatch.setattr(space_archive_keys, "job_state", lambda _: None)
    try:
        space_archive_keys.queue(actor, space, archive.pk, "purge")
        with pytest.raises(space_archive_keys.ArchiveKeyConflict) as raised:
            space_archive_keys.queue(actor, space, archive.pk, "purge")
        assert raised.value.status_code == 409
        assert raised.value.detail["code"] == "archive_job_running"
    finally:
        cache.delete_many([space_archive_keys._key(archive.pk), space_archive_keys._reservation_key(archive.pk)])


def test_apply_claim_is_safe_even_when_two_workers_read_the_same_unclaimed_op(monkeypatch):
    space = make_space("restore-claim")
    archive = _archive(space=space)
    op = Op.objects.create(makerspace=space, archive=archive, stage=Op.Stage.APPLYING)
    safety = Mock(return_value=archive)
    monkeypatch.setattr(Op.objects, "select_related", lambda *_: SimpleNamespace(get=lambda **_: copy(op)))
    monkeypatch.setattr(space_restore_runner, "_safety_backup", safety)
    monkeypatch.setattr(space_restore_runner, "_apply_and_restore_objects", lambda _: {
        "removed": {}, "restored": {}, "money_after_restore_point": [],
    })
    monkeypatch.setattr("apps.backup.space_restore_notifications.notify_outcome", Mock())
    assert space_restore_runner.run_apply(op.pk).stage == Op.Stage.COMPLETED
    assert space_restore_runner.run_apply(op.pk).stage == Op.Stage.COMPLETED
    safety.assert_called_once()


@pytest.mark.django_db(transaction=True)
def test_post_commit_object_failure_is_retryable_without_reapplying_rows(monkeypatch):
    from apps.backup import space_restore_apply, space_restore_objects, space_restore_staging

    space = make_space("restore-objects-retry")
    archive = _archive(space=space)
    op = Op.objects.create(makerspace=space, archive=archive, stage=Op.Stage.APPLYING, preview_fingerprint="same")
    safety = Mock(return_value=archive)
    monkeypatch.setattr(space_restore_runner, "_safety_backup", safety)
    monkeypatch.setattr("apps.tenant_migration.source_gate.quiesced_snapshot", lambda *_, **__: transaction.atomic())
    monkeypatch.setattr("apps.tenant_migration.gate_runtime.http_boundary_tenant_write", lambda _: nullcontext())
    monkeypatch.setattr("apps.backup.space_restore_preview.live_fingerprint", lambda _: "same")
    monkeypatch.setattr("apps.backup.space_restore_preview.rows_after_restore_point", lambda *_: [])
    monkeypatch.setattr("apps.backup.station_revocation.revoke_station_credentials", lambda **_: 0)
    monkeypatch.setattr("apps.data_export.loan_context_integrity.validate_loan_context_import", lambda _: None)
    monkeypatch.setattr("apps.makerspaces.loan_context_generations.rotate", lambda _, *_rest: None)
    monkeypatch.setattr("apps.backup.space_restore_notifications.notify_outcome", Mock())
    monkeypatch.setattr(space_restore_staging, "opened_space_archive", lambda *_: nullcontext(object()))
    monkeypatch.setattr(space_restore_objects, "referenced_keys", lambda _: {("private", "expected-key")})

    def apply(locked, _archive, *, spare=None):  # the data key the restore asked for before closing the space
        type(space).objects.filter(pk=locked.pk).update(name="restored rows")
        return {"removed": {}, "restored": {}}

    apply_rows = Mock(side_effect=apply)
    monkeypatch.setattr(space_restore_apply, "apply_space_restore", apply_rows)
    restore_files = Mock(side_effect=[TenantObjectStorageError("offline"), {"archived": set(), "objects_restored": 1}])
    monkeypatch.setattr(space_restore_objects, "restore_objects", restore_files)

    failed = space_restore_runner.run_apply(op.pk)
    assert failed.stage == Op.Stage.FAILED and failed.error_code == "objects_incomplete"
    assert failed.report["rows_restored"] is True
    space.refresh_from_db()
    assert space.name == "restored rows"
    completed = space_restore_runner.retry_space_objects(op.pk)
    assert completed.stage == Op.Stage.COMPLETED and completed.error_code == ""
    assert completed.report["objects_restored"] == 1
    assert restore_files.call_args.kwargs["allowed_keys"] == {("private", "expected-key")}
    apply_rows.assert_called_once()
    safety.assert_called_once()
