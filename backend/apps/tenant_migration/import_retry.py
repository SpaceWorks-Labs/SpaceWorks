"""Finish an import that stopped after its tenant rows were committed.

The space already exists on this server in the importing state, with its people and rows, so a
second import of the same archive would collide with the first. This puts the archive's files
back in staging from the same archive and runs the ordinary finalization again. The same goes for
an import that completed but was never switched on, and whose files were cleaned up at expiry. It
never contacts or changes the source.
"""

import hmac

from django.db import transaction
from django.utils.translation import gettext

from apps.core.lock_order import lock_audited_rows
from apps.audit import services as audit
from apps.backup.digests import sha256_file

from . import object_storage
from .archive_abort import refuse_aborted_archive
from .import_run_lock import import_run_lock
from .models_import_job import TenantImportJob
from .models_import_objects import TenantImportObject
from .models_protocol import MigrationPairing
from .selfhost_move_import import SelfHostImportError, _activate, import_running, unfinished

Status = TenantImportJob.Status


def retry_import(actor, job_id, archive, sha256, *, activate=True):
    """Resume one stopped import and, for a file handed over offline, activate the space."""
    from .services_import_job import _require_superadmin, run_import_job

    _require_superadmin(actor)
    job = TenantImportJob.objects.filter(pk=job_id).first()
    if job is None:
        raise SelfHostImportError("not_found", gettext("No import with this number exists on this server."))
    if not hmac.compare_digest(job.source_archive_digest, sha256) or not hmac.compare_digest(
        sha256_file(archive), sha256
    ):
        raise SelfHostImportError("archive_mismatch", gettext("This is not the archive that import was started with."))
    refuse_aborted_archive(sha256)
    if job.status not in (Status.FAILED, Status.MATERIALIZING, Status.FINALIZING, Status.COMPLETED):
        raise nothing_to_retry()
    if job.status == Status.FAILED or _files_cleaned_up(job):
        _restage(actor, job, archive)
    if job.status != Status.COMPLETED:
        try:
            job = run_import_job(job.pk, actor_id=actor.pk, target_identity=job.run_request.get("target_identity"))
        except Exception as exc:
            job.refresh_from_db()
            raise unfinished(job) from exc
    if job.status != Status.COMPLETED:
        raise unfinished(job)
    # Only a file handed over offline goes live here; a paired move waits for the source's receipt.
    offline = job.run_request.get("offline") and not MigrationPairing.objects.filter(migration_id=job.pk).exists()
    waiting = job.target_makerspace is not None and job.target_makerspace.lifecycle_state == "importing"
    if activate and offline and waiting:
        _activate(job)
        audit.record(actor, "selfhost_move.imported", makerspace=job.target_makerspace, target=job, meta={
            "status": "active", "source_archive_digest": sha256, "people": job.identity_decisions.count()})
    return TenantImportJob.objects.select_related("target_makerspace").get(pk=job.pk)


def nothing_to_retry():
    return SelfHostImportError("nothing_to_retry", gettext(
        "This import stopped before it created the space, so nothing was kept. "
        "Run the import again without --retry."))


def _files_cleaned_up(job):
    """An import that finished but was never switched on loses its files at expiry (import_rollback)."""
    return (
        job.status == Status.COMPLETED and job.target_makerspace is not None
        and job.target_makerspace.lifecycle_state == "importing"
        and job.import_objects.filter(state=TenantImportObject.State.ROLLED_BACK).exists()
    )


def _restage(actor, job, archive):
    with import_run_lock(job.pk) as lock:
        if not lock.acquired:
            raise import_running()
        target = job.target_makerspace
        if target is None or not job.materialization_report:
            raise nothing_to_retry()
        if target.lifecycle_state != "importing":
            raise SelfHostImportError("not_importing", gettext("The imported space is not waiting to be finished."))
        _restore_staging(job, archive)
        _requeue(actor, job)
    job.refresh_from_db()


def _restore_staging(job, archive):
    from .import_staging import decrypted_archive
    from .insertion_errors import ImportVerificationError
    from .object_export import WITHOUT_FILE, object_member_path
    from .object_import import _manifest_records, _verify_local_member, rollback_import_objects

    # The cleanup sweep may not have reached this job yet; afterwards no row owns a stored file.
    rollback_import_objects(job)
    rows = {row.source_key: row for row in job.import_objects.all()}
    with decrypted_archive(archive) as (root, _carried):
        records = {
            record["source_key"]: record for record in _manifest_records(root)
            if record.get("retention_state") not in WITHOUT_FILE
        }
        if set(records) != set(rows):
            raise ImportVerificationError("The archive does not hold the files this import recorded.")
        for key, row in rows.items():
            record = records[key]
            if (row.bucket_kind, row.size, row.sha256, row.content_type) != (
                record["bucket_kind"], record["size"], record["sha256"], record["content_type"],
            ):
                raise ImportVerificationError(f"Existing object journal conflicts with {key!r}.")
            if object_storage.object_exists(row.bucket_kind, row.target_key):
                raise ImportVerificationError(f"Another file now uses the place of {key!r}.")
            member = root / object_member_path(row.bucket_kind, key)
            _verify_local_member(member, record)
            object_storage.upload_staged(row.staging_key, member)


@transaction.atomic
def _requeue(actor, job):
    from .services_import_run import extend_import_retention

    locked = lock_audited_rows(TenantImportJob.objects.filter(pk=job.pk), role="lock_only",
                               tenant_field="target_makerspace_id").get()
    if locked.status not in (Status.FAILED, Status.COMPLETED):
        raise import_running()
    locked.import_objects.update(
        state=TenantImportObject.State.STAGED, claimed_at=None, quota_charged_at=None,
    )
    locked.status = Status.FINALIZING
    locked.actor = actor
    locked.finalization_attempts = 0
    locked.failure_code = locked.failure_detail = ""
    locked.terminal_at = None
    extend_import_retention(locked)
    locked.save(update_fields=(
        "status", "actor", "finalization_attempts", "failure_code", "failure_detail",
        "terminal_at", "expires_at", "updated_at",
    ))
    audit.record(
        actor, "tenant_migration.import_run_requested", makerspace=locked.target_makerspace, target=locked,
        meta={"import_id": str(locked.pk), "format_version": 1},
    )
