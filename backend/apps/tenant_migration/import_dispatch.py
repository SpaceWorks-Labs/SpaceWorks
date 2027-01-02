"""Record that an accepted import never reached a worker."""

from django.db import transaction
from django.utils import timezone

from apps.audit import services as audit

from .models_import_job import TenantImportJob


@transaction.atomic
def fail_undispatched_import(job, actor):
    """Fail the claimed import, unless a worker took it although the broker reported an error."""
    now = timezone.now()
    failed = TenantImportJob.objects.filter(
        pk=job.pk, status=TenantImportJob.Status.MATERIALIZING, run_attempt=job.run_attempt,
        target_makerspace__isnull=True,
    ).update(
        status=TenantImportJob.Status.FAILED, failure_code="worker_unavailable",
        failure_detail="The tenant import worker is unavailable.", terminal_at=now, updated_at=now,
    )
    if failed:
        audit.record(
            actor, "tenant_migration.import_run_refused", target=job,
            meta={"import_id": str(job.pk), "failure_code": "worker_unavailable", "format_version": 1},
        )
    return bool(failed)
