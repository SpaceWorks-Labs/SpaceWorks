import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.core.lock_order import lock_makerspace_rows, lock_makerspaces, lock_related_makerspaces
from apps.admin_api import bulk_import
from apps.admin_api.models import BulkImportJob
from apps.tenant_migration.gate_errors import SourceMigrationGateError

logger = logging.getLogger(__name__)
IMPORT_PAYLOAD_RETENTION = timedelta(days=30)


@shared_task
def purge_expired_import_payloads():
    """Keep job counts and status after deleting the source and detailed results."""
    from apps.audit.services import record
    from apps.operations.cloud_jobs import rotation
    from apps.tenant_migration.gate_runtime import fanout_tenant_write

    cutoff = timezone.now() - IMPORT_PAYLOAD_RETENTION
    expired = BulkImportJob.objects.filter(
        completed_at__lte=cutoff,
        status__in=(BulkImportJob.Status.COMPLETED, BulkImportJob.Status.FAILED),
    ).exclude(result__contains={"payload_expired": True}).filter(
        ~Q(upload="") | ~Q(rows=[]) | ~Q(mapping={}) | ~Q(result={}) | ~Q(error=""),
    )
    # In turn: a job whose file cannot be deleted stays expired and must not hold back the others.
    ids = rotation.take(expired, "bulk-import-payload", 100)
    candidates = list(expired.filter(pk__in=ids).order_by("completed_at", "pk").values_list("makerspace_id", "pk"))
    counts = {"purged": 0, "skipped": 0}
    for space_id, job_id in candidates:
        try:
            with fanout_tenant_write(space_id, operation="bulk_import_retention", counts=counts) as admitted:
                if not admitted:
                    continue
                # The file is deleted with no row lock: a crash keeps it named on the job for the next run.
                with transaction.atomic():
                    job = _locked_expired_job(expired, space_id, job_id)
                    upload = job.upload if job is not None else None
                if job is None:
                    continue
                if upload:
                    _delete_import_upload(upload)
                with transaction.atomic():
                    job = _locked_expired_job(expired, space_id, job_id)
                    if job is None:
                        continue
                    outcome = {key: job.result[key] for key in ("applied", "partial", "valid")
                               if isinstance(job.result.get(key), bool)}
                    job.upload, job.rows, job.mapping, job.error = "", [], {}, ""
                    job.result = {"payload_expired": True, **outcome}
                    job.save(update_fields=["upload", "rows", "mapping", "result", "error", "updated_at"])
                    record(None, "bulk_import.payload_expired", makerspace=job.makerspace, meta={"count": 1})
                counts["purged"] += 1
        except Exception as exc:
            counts["skipped"] += 1
            logger.warning("bulk_import_retention_failed", extra={"error_type": type(exc).__name__})
    return counts


def _locked_expired_job(expired, space_id, job_id):
    # An archived space's import files expire like any other's.
    list(lock_makerspace_rows((space_id,), role="write", no_key=True, archived_cleanup=(space_id,)))
    return expired.select_for_update().filter(pk=job_id, makerspace_id=space_id).first()


def _delete_import_upload(upload):
    from storages.backends.s3 import S3Storage
    from storages.utils import clean_name

    from apps.object_storage import delete_all_versions

    storage = upload.storage
    if isinstance(storage, S3Storage):
        delete_all_versions(storage.connection.meta.client, bucket=storage.bucket_name,
                            key=storage._normalize_name(clean_name(upload.name)))
    else:
        storage.delete(upload.name)


@shared_task(bind=True, max_retries=0)
def process_bulk_import_job(self, job_id):
    job = _claim_job(job_id)
    if job is None:
        return
    try:
        rows = _job_rows(job)
        _update_running_job(job,
            total_rows=len(rows),
            processed_rows=0,
        )
        progress = _progress_updater(job)
        if job.mode == BulkImportJob.Mode.APPLY:
            result = bulk_import.apply_import(
                job.actor,
                job.makerspace,
                rows,
                job.mapping,
                progress_callback=progress,
                allow_partial=True,
            )
        else:
            result = bulk_import.preview_import(
                job.makerspace,
                rows,
                job.mapping,
                progress_callback=progress,
            )
        _complete_job(job, result, len(rows))
    except SourceMigrationGateError:
        raise
    except Exception as exc:  # worker boundary: capture bad files and unexpected failures.
        logger.exception("Bulk import job %s failed.", job_id)
        _update_running_job(job,
            status=BulkImportJob.Status.FAILED,
            error=str(exc) or exc.__class__.__name__,
            completed_at=timezone.now(),
        )


def _claim_job(job_id):
    with transaction.atomic():
        job = (
            lock_related_makerspaces(
                BulkImportJob.objects.select_related('makerspace', 'actor')
                .filter(pk=job_id), role="write",
            ).select_for_update(of=('self', 'actor')).first()
        )
        if job is None or job.status != BulkImportJob.Status.PENDING:
            return None
        from apps.accounts import rbac
        from apps.operations.cloud_jobs.authority import allowed
        if not allowed(job.actor, rbac.Action.EDIT_INVENTORY, job.makerspace_id):
            job.status, job.error, job.completed_at = "failed", "Requester authority changed.", timezone.now()
            job.save(update_fields=["status", "error", "completed_at", "updated_at"])
            return None
        from apps.makerspaces.platform import module_enabled
        if not module_enabled(job.makerspace, "bulk_import"):
            # Switched off after the upload (#183B): never run, like a switched-off card job.
            job.status, job.error, job.completed_at = "failed", "Bulk import is switched off.", timezone.now()
            job.save(update_fields=["status", "error", "completed_at", "updated_at"])
            return None
        job.status = BulkImportJob.Status.RUNNING
        job.error = ""
        job.save(update_fields=["status", "error", "updated_at"])
        return job


def _job_rows(job):
    if job.rows:
        return job.rows
    if not job.upload:
        raise ValueError("Bulk import job has no file or rows.")
    with job.upload.open("rb"):
        return bulk_import.rows_from_upload(job.upload)


@transaction.atomic
def _update_running_job(job, **changes):
    lock_makerspaces((job.makerspace_id,), role="write")
    return BulkImportJob.objects.filter(
        pk=job.pk, makerspace_id=job.makerspace_id, status=BulkImportJob.Status.RUNNING,
    ).update(**changes)


def _progress_updater(job):
    last_saved = {"value": 0}

    def update(processed, total):
        if processed != total and processed - last_saved["value"] < 100:
            return
        last_saved["value"] = processed
        _update_running_job(job, processed_rows=processed)

    return update


def _complete_job(job, result, total_rows):
    summary = result.get("summary") or {}
    _update_running_job(job,
        status=BulkImportJob.Status.COMPLETED,
        result=result,
        total_rows=total_rows,
        processed_rows=total_rows,
        created_count=result.get("created") or summary.get("create") or 0,
        updated_count=result.get("updated") or summary.get("update") or 0,
        error_count=summary.get("errors") or len(result.get("errors") or []),
        warning_count=summary.get("warnings") or len(result.get("warnings") or []),
        completed_at=timezone.now(),
    )

