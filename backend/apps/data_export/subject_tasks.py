"""Celery and beat-less recovery for personal exports."""
from contextlib import nullcontext

from apps.operations.cloud_jobs import bounded, rotation


from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.accounts import rbac
from apps.core.lock_order import lock_makerspaces
from apps.operations.sweep_isolation import keep_going
from apps.space_controls.personal_rights import leaving
from apps.tenant_migration.gate_runtime import fanout_tenant_write

from . import services
from .models import DataExportJob
from .paused_download import operator_files
from .subject_services import SUBJECT_FIDELITY, record_failure, run_subject_export


@shared_task(max_retries=0)
def run_subject_export_task(job_id):
    run_subject_export(job_id)


@shared_task(max_retries=0)
def sweep_subject_exports_task():
    counts = {"processed": 0, "skipped": 0}
    # A paused space runs no scheduled work, except the copy the platform operator prepares for a person (decision 2365).
    for exports, label, permit in (
        (rbac.scope_for_scheduled_work(DataExportJob.objects.all()), "subject-exports", nullcontext),
        (operator_files(), "subject-exports-paused", leaving),
    ):
        with permit():
            # In turn: exports that are still running stay in this list and must not hide the waiting ones.
            jobs = rotation.turn(exports.filter(
                fidelity=SUBJECT_FIDELITY,
                status__in=(DataExportJob.Status.PENDING, DataExportJob.Status.RUNNING),
                expires_at__gt=timezone.now(),
            ), label, 20)
            for job in bounded.page(jobs, label):
                with (keep_going("subject_export_recovery", job_id=str(job.pk)),
                      fanout_tenant_write(job.makerspace_id, operation="subject_export_recovery",
                                          counts=counts) as process):
                    if process and _recover(job):
                        counts["processed"] += 1
    return counts


def _recover(job):
    """Run one waiting export; end one whose worker is gone. True when an export was run."""
    if job.status != DataExportJob.Status.RUNNING:
        if job.expires_at <= timezone.now():
            return False
        run_subject_export(job.pk)
        return True
    if job.deadline_at and job.deadline_at < timezone.now():
        with transaction.atomic():
            lock_makerspaces((job.makerspace_id,), role="write")
            scoped = rbac.scope_for_scheduled_work(DataExportJob.objects.all(), makerspace_id=job.makerspace_id)
            locked = scoped.select_for_update().get(pk=job.pk)
            if locked.status == "running" and locked.deadline_at < timezone.now():
                services._fail_job(locked, DataExportJob.FailureCode.DEADLINE_EXCEEDED,
                                   "The personal export worker deadline expired.",
                                   delete_on_commit=True, queryset=scoped)
                record_failure(locked, DataExportJob.FailureCode.DEADLINE_EXCEEDED)
    return False
