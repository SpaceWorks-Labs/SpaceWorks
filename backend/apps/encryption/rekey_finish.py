"""Finishing a key job: retire what nothing references any more, record it, tell the managers."""

import logging

from django.utils import timezone

from apps.audit import services as audit

from .crypto import PiiUnavailable
from .key_references import reference_to
from .models import MakerspaceEncryptionKey
from .models_rotation import KeyRotationJob

Kind = KeyRotationJob.Kind
logger = logging.getLogger(__name__)


def version_referenced(makerspace_id, version):
    """True while any stored value of the space, history included, still needs ``version``."""
    needed_by = reference_to(makerspace_id, version)
    if needed_by is not None:
        logger.info("encryption_key_version_retained", extra={
            "makerspace_id": makerspace_id, "version": version, "needed_by": needed_by})
    return needed_by is not None


def _retire_old_versions(job):
    from .services import disable_dek

    retained = []
    old = MakerspaceEncryptionKey.objects.filter(
        makerspace_id=job.makerspace_id, version__lt=job.to_version).exclude(status="disabled").order_by("version")
    for key in old:
        if version_referenced(job.makerspace_id, key.version):
            retained.append(key.version)
            continue
        try:
            disable_dek(job.makerspace_id, key.version)
        except PiiUnavailable:
            retained.append(key.version)
    return retained


def _close(job, status):
    job.status = status
    job.completed_at = timezone.now()
    job.save(update_fields=["status", "completed_at", "retained_versions", "error_code", "updated_at"])


def finish(job):
    makerspace = job.makerspace
    if job.kind == Kind.SEARCH_REINDEX:
        from .search_keys import activate
        activate(job.makerspace_id, job.to_version)
        _close(job, KeyRotationJob.Status.COMPLETED)
        audit.record(None, "encryption.search_reindexed", makerspace=makerspace, target=job,
                     meta={"job_id": job.pk, "to_version": job.to_version, "rows": job.rows_done})
        return
    job.retained_versions = _retire_old_versions(job)
    _close(job, KeyRotationJob.Status.COMPLETED)
    if job.kind == Kind.EMERGENCY_REKEY:
        audit.record(None, "encryption.emergency_rekey_completed", makerspace=makerspace, target=job, meta={
            "job_id": job.pk, "to_version": job.to_version, "rows": job.rows_done,
            "skipped": job.rows_skipped, "retained_versions": job.retained_versions})
        from .key_notifications import notify
        notify(job)
        return
    audit.record(None, "encryption.key_rotation_completed", makerspace=makerspace, target=job, meta={
        "job_id": job.pk, "to_version": job.to_version, "rows": job.rows_done,
        "skipped": job.rows_skipped, "retained_versions": job.retained_versions})


def fail(job):
    _close(job, KeyRotationJob.Status.FAILED)
    audit.record(None, "encryption.key_job_failed", makerspace=job.makerspace, target=job,
                 meta={"job_id": job.pk, "kind": job.kind, "error": job.error_code})
    if job.kind == Kind.EMERGENCY_REKEY:
        from .key_notifications import notify
        notify(job)
