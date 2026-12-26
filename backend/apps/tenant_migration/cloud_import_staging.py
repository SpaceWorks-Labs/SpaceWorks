"""Managed staging carries only encrypted, digest-bound locators between jobs."""
from django.utils.translation import gettext
import logging
from pathlib import Path
import tempfile

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.accounts.models import User
from apps.backup.digests import sha256_file
from apps.backup.managed import staging
from .archive_stream import PortableArchive
from .import_faults import hold_for_retry, passing_fault
from .import_staging import decrypted_archive, seal_rows_sidecar
from .models_import_job import TenantImportJob
from .services_import_job import _require_superadmin
from .target_encryption import require_target_encryption

logger = logging.getLogger(__name__)


def _assemble(job):
    """Put the uploaded parts together here, in the job, not in the request that completed the upload."""
    from .cloud_import_upload import assemble
    locator = assemble(job)
    with transaction.atomic():
        staging.select(locator)
        TenantImportJob.objects.filter(pk=job.pk, status=TenantImportJob.Status.PENDING).update(archive_path=locator)
    job.archive_path = locator


def stage(job_id, actor_id):
    from .services_import_staging import (
        _claim_staging_lease, _persist_staging_failure, _publish_staging, _staging_fence,
    )
    from apps.operations.cloud_jobs.admission import admit_import
    if not admit_import(TenantImportJob.objects.filter(pk=job_id).first()):
        return TenantImportJob.objects.get(pk=job_id)
    claim = _claim_staging_lease(job_id)
    if claim is None:
        return TenantImportJob.objects.filter(pk=job_id).first()
    token, job = claim
    actor = User.objects.filter(pk=actor_id).first()
    fetching = True
    try:
        _require_superadmin(actor)
        if job.archive_path.startswith("cloud-upload:"):
            _assemble(job)
        with staging.materialize(job.archive_path) as local:
            fetching = False
            if sha256_file(local) != job.source_archive_digest:
                raise ValidationError(gettext("The encrypted archive digest does not match."))
            require_target_encryption()
            with decrypted_archive(local) as (root, _carried):
                from .archive_envelope import FORMAT, READABLE_FORMAT_VERSIONS
                from .pairing import _validated_identity
                portable = PortableArchive(root)
                manifest = portable.json("migration-manifest.json")
                if manifest.get("format") != FORMAT or manifest.get("format_version") not in READABLE_FORMAT_VERSIONS:
                    raise ValidationError(gettext("The tenant migration format is unsupported."))
                source = manifest.get("source", {}).get("makerspace", {})
                identity = _validated_identity(manifest.get("source", {}).get("deployment"), "source")
                users = list(portable.rows("accounts.User"))
                with tempfile.TemporaryDirectory(prefix="spaceworks-rows-") as directory:
                    path = Path(directory, "rows.age")
                    with path.open("xb") as output:
                        seal_rows_sidecar(root, output)
                    locator = staging.store(path, owner=job.pk, label="rows", expires_at=job.expires_at)
        _publish_staging(job_id, token, None, manifest, source, identity, users, actor, locator=locator)
    except Exception as exc:
        fault = passing_fault(exc, fetching=fetching)
        if fault is None:
            _persist_staging_failure(job_id, token, actor, exc, None)
        else:
            logger.warning("tenant_import_staging_deferred", extra={"job_id": str(job_id), "error_type": type(exc).__name__})
            with _staging_fence(job_id, token) as owned:
                if owned is not None:
                    hold_for_retry(*owned, actor, *fault)
    return TenantImportJob.objects.filter(pk=job_id).first()
