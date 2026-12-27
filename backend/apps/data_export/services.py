"""Short transactional lifecycle operations around the long-running export."""

from django.utils.translation import gettext
import hashlib
import hmac
import logging
import os
import secrets
import uuid
from contextlib import nullcontext
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.lock_order import lock_audited_rows, lock_makerspace, lock_makerspaces
from apps.audit import services as audit
from apps.data_export import storage
from apps.data_export.models import DataExportJob
from apps.data_export.pii_window import ExportWindowClosed, download_refused, require_requester_window
from apps.data_export.run_limits import run_seconds
from apps.data_export.runner import ExportDeadlineExceeded, ExportIntegrityError, build_archive
from apps.data_export.types import Fidelity
from apps.makerspaces import limits
from apps.tenant_migration.gate_runtime import http_boundary_tenant_write
from apps.tenant_migration.move_download import holds_own_freeze

logger = logging.getLogger(__name__)


class DownloadTokenError(RuntimeError):
    pass


def create_export_job(actor, makerspace):
    """Serialize the quota check and creation on the tenant row lock."""
    now = timezone.now()
    job_id = uuid.uuid4()
    with transaction.atomic():
        locked = lock_makerspace(makerspace.pk, role="write")
        limits.check_quota(locked, "data_exports", adding=1)
        job = DataExportJob.objects.create(
            id=job_id,
            makerspace=locked,
            requested_by=actor,
            fidelity=Fidelity.REDACTED.value,
            object_key=f"data-exports/{locked.pk}/{job_id}.zip",
            expires_at=now + timedelta(seconds=settings.DATA_EXPORT_RETENTION_SECONDS),
        )
        audit.record(
            actor,
            "data_export.requested",
            makerspace=locked,
            target=job,
            meta={
                "fidelity": Fidelity.REDACTED.value,
                **_row_count_meta(job),
            },
        )
    return job


def run_export_job(job_id):
    # SUBJECT archives have their own ownership projection and may never enter the
    # tenant-wide runner, including when an operator accidentally queues this task.
    if not DataExportJob.objects.filter(pk=job_id).exclude(fidelity="SUBJECT").exists():
        return None
    job = _claim_job(job_id)
    if job is None:
        return None
    tempdir = None
    try:
        require_requester_window(job)
        zip_path, manifest, tempdir = build_archive(job)
        size = os.path.getsize(zip_path)
        storage.upload_archive(job.object_key, zip_path)
        _finalize_job(job.pk, manifest, size)
    except ExportDeadlineExceeded as exc:
        _fail_job(
            job,
            DataExportJob.FailureCode.DEADLINE_EXCEEDED,
            str(exc),
            {
                "deadline": {"outcome": "exhausted", "seconds": settings.DATA_EXPORT_DEADLINE_SECONDS},
                "last_dataset": exc.dataset,
                "rows_completed": exc.rows_completed,
            },
        )
    except ExportWindowClosed as exc:
        _fail_job(job, DataExportJob.FailureCode.PII_ACCESS_REQUIRED, str(exc))
    except ExportIntegrityError as exc:
        _fail_job(job, DataExportJob.FailureCode.INTEGRITY_ERROR, str(exc))
    except ValidationError as exc:
        _fail_job(job, DataExportJob.FailureCode.QUOTA_EXCEEDED, str(exc))
    except storage.ExportStorageError as exc:
        _fail_job(job, DataExportJob.FailureCode.STORAGE_ERROR, str(exc))
    except Exception as exc:  # Worker boundary: persist a typed terminal outcome.
        logger.exception(
            "data_export_failed",
            extra={"job_id": str(job.pk), "makerspace_id": job.makerspace_id},
        )
        _fail_job(
            job,
            DataExportJob.FailureCode.INTERNAL_ERROR,
            "The export failed unexpectedly.",
        )
    finally:
        if tempdir is not None:
            tempdir.cleanup()
    return DataExportJob.objects.filter(pk=job_id).first()


def _claim_job(job_id, *, queryset=None):
    queryset = DataExportJob.objects.all() if queryset is None else queryset
    from apps.data_export.tasks import recover_expired_job
    from apps.operations.cloud_jobs.authority import prepare_export_claim, export_allowed
    if not prepare_export_claim(queryset, job_id):
        recover_expired_job(queryset.exclude(fidelity="SUBJECT"), job_id)
        return None
    with transaction.atomic():
        rows = queryset.select_related("makerspace", "requested_by").filter(pk=job_id)
        job = lock_audited_rows(rows, role="write", of=("self",)).first()
        if job is None or job.status != DataExportJob.Status.PENDING:
            return None
        now = timezone.now()
        if job.expires_at <= now:
            _fail_job(job, DataExportJob.FailureCode.DEADLINE_EXCEEDED, gettext("The export expired before it could start."), queryset=queryset)
            return None
        if not export_allowed(job):
            return None
        job.status = DataExportJob.Status.RUNNING
        job.started_at = now
        job.deadline_at = now + timedelta(seconds=run_seconds(job.fidelity))
        job.failure_code = ""
        job.failure_detail = ""
        job.save(
            update_fields=(
                "status", "started_at", "deadline_at", "failure_code",
                "failure_detail", "updated_at",
            )
        )
        if job.fidelity == "SUBJECT":
            audit.record(job.requested_by, "subject_export.started", makerspace=job.makerspace, target=job)
        else:
            audit.record(job.requested_by, "data_export.started", makerspace=job.makerspace, target=job)
        return job


@transaction.atomic
def _finalize_job(job_id, manifest, size, *, queryset=None):
    queryset = DataExportJob.objects.all() if queryset is None else queryset
    jobs = queryset.filter(pk=job_id)
    seed = jobs.first()
    if seed is None:
        storage.require_running(seed)
    space = lock_makerspace(seed.makerspace_id, role="write")
    job = jobs.select_for_update(of=("self",)).select_related("makerspace", "requested_by").filter(makerspace=space).first()
    storage.require_running(job)
    limits.add_storage(space, size)
    storage.require_running(job)
    job.status = DataExportJob.Status.AVAILABLE
    job.accounted_size_bytes = size
    job.manifest = manifest
    job.snapshot_at = manifest["snapshot_at"]
    job.completed_at = timezone.now()
    job.save(update_fields=(
        "status", "accounted_size_bytes", "manifest", "snapshot_at", "completed_at", "updated_at",
    ))
    audit.record(
        job.requested_by, "data_export.completed", makerspace=job.makerspace, target=job,
        meta={
            "fidelity": job.fidelity, "row_counts": manifest["row_counts"],
            "total_rows": manifest["total_rows"], "storage_bytes_charged": size,
            "storage_bytes_before": space.storage_bytes_used, "storage_bytes_after": space.storage_bytes_used + size,
        },
    )


def _fail_job(job, code, detail, manifest=None, *, queryset=None, delete_on_commit=False, cleanup=True):
    queryset = DataExportJob.objects.all() if queryset is None else queryset
    if job.status not in {DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING}:
        return False
    with transaction.atomic():
        lock_makerspaces((job.makerspace_id,), role="write")
        claimed = queryset.filter(pk=job.pk, makerspace_id=job.makerspace_id, status=job.status).update(
            status=DataExportJob.Status.FAILED,
            failure_code=code,
            failure_detail=detail[:500],
            manifest=manifest or {},
            completed_at=timezone.now(),
            accounted_size_bytes=0,
            download_token_digest="",
            download_token_expires_at=None,
            download_token_consumed_at=None,
            download_issued_to=None,
        )
        if claimed and job.fidelity != "SUBJECT":
            audit.record(
                job.requested_by, "data_export.failed", makerspace=job.makerspace, target=job,
                meta={"fidelity": job.fidelity, "failure_code": code},
            )
    if claimed and cleanup and job.status == DataExportJob.Status.RUNNING:
        if delete_on_commit:
            # Caller holds a row lock and writes an audit row after this: the bucket call runs only once that commits.
            key = job.object_key
            transaction.on_commit(lambda: storage.delete_failed_upload(key), robust=True)
        else:
            storage.delete_failed_upload(job.object_key)
    return bool(claimed)


def issue_download_token(job, actor):
    if job.fidelity == "SUBJECT":
        raise ValidationError({"detail": gettext("Personal exports require the owner download endpoint.")})
    raw = secrets.token_urlsafe(32)
    with transaction.atomic():
        lock_makerspaces((job.makerspace_id,), role="lock_only" if holds_own_freeze(job) else "write")
        locked = DataExportJob.objects.select_for_update(of=("self",)).select_related("makerspace").get(pk=job.pk)
        now = timezone.now()
        if locked.status != DataExportJob.Status.AVAILABLE or locked.expires_at <= now:
            raise ValidationError({"detail": gettext("This export is not available for download.")})
        locked.download_token_digest = _token_digest(raw)
        locked.download_token_expires_at = min(
            locked.expires_at, now + timedelta(seconds=settings.DATA_EXPORT_DOWNLOAD_TTL_SECONDS),
        )
        locked.download_token_consumed_at = None
        locked.download_issued_to = actor
        locked.save(update_fields=("download_token_digest", "download_token_expires_at",
                                   "download_token_consumed_at", "download_issued_to", "updated_at"))
        audit.record(
            actor, "data_export.download_url_issued", makerspace=locked.makerspace,
            target=locked, meta=_row_count_meta(locked),
        )
    return raw, locked.download_token_expires_at


def consume_download_token(job_id, raw_token):
    return _claim_download(job_id, raw_token, None)[0]


def open_download(job_id, raw_token, admit=lambda _person: None):
    return _claim_download(job_id, raw_token, storage.open_archive, admit)


def _claim_download(job_id, raw_token, opener, admit=lambda _person: None):
    query = DataExportJob.objects.select_related("makerspace").filter(pk=job_id)
    digest = _token_digest(raw_token)
    job = query.first()
    _validate_download(job, digest, timezone.now())
    if download_refused(job):
        raise DownloadTokenError("The download link is invalid, expired, or already used.")
    admit(job.download_issued_to_id)  # may refuse (503) before the link is used up
    frozen = holds_own_freeze(job)  # the move's own archive: the middleware holds the gate lock for it
    with nullcontext() if frozen else http_boundary_tenant_write(job.makerspace_id), transaction.atomic():
        lock_makerspaces((job.makerspace_id,), role="lock_only" if frozen else "write")
        job = query.filter(makerspace_id=job.makerspace_id).select_for_update(of=("self",)).first()
        now = timezone.now()
        _validate_download(job, digest, now)
        meta = {**_row_count_meta(job), "issuer_id": job.download_issued_to_id,
                "expires_at": job.download_token_expires_at.isoformat()}
        try:
            body = opener(job.object_key) if opener else None
        except storage.ExportStorageError as exc:
            failure = exc
            audit.record(None, "data_export.download_open_failed", makerspace=job.makerspace, target=job,
                         meta={"issuer_id": meta["issuer_id"], "expires_at": meta["expires_at"]})
        else:
            job.download_token_consumed_at = now
            job.save(update_fields=("download_token_consumed_at", "updated_at"))
            audit.record(None, "data_export.downloaded", makerspace=job.makerspace, target=job, meta=meta)
            return job, body
    raise failure


def _validate_download(job, digest, now):
    if not (
        job and job.fidelity != "SUBJECT" and job.status == DataExportJob.Status.AVAILABLE
        and job.expires_at > now and job.download_token_digest and job.download_token_consumed_at is None
        and job.download_token_expires_at and job.download_token_expires_at > now
        and hmac.compare_digest(job.download_token_digest, digest)
    ):
        raise DownloadTokenError("The download link is invalid, expired, or already used.")


def _token_digest(raw):
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _row_count_meta(job):
    manifest = job.manifest or {}
    meta = {
        "row_counts": manifest.get("row_counts", {}),
        "total_rows": manifest.get("total_rows", 0),
    }
    if job.fidelity == Fidelity.PORTABLE.value:
        migration = getattr(job, "migration_export", None)
        meta.update(export_id=str(job.pk), format_version=migration.format_version if migration else 0)
    return meta
