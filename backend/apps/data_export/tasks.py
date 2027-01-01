from datetime import timedelta

from apps.core.lock_order import lock_audited_rows, lock_makerspace, lock_makerspaces
from apps.operations.cloud_jobs import bounded
from celery import shared_task
from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from django.utils.translation import gettext

from apps.accounts import rbac
from apps.audit import services as audit
from apps.data_export import storage
from apps.data_export.models import DataExportJob
from apps.data_export.services import _fail_job, run_export_job
from apps.makerspaces.limits_usage import release_storage_locked
from apps.makerspaces.models import Makerspace
from apps.operations.sweep_isolation import keep_going
from apps.space_controls.write_policy import retention_makerspaces
from apps.tenant_migration.gate_runtime import fanout_tenant_write
from apps.tenant_rls.context import tenant_context
from .subject_tasks import run_subject_export_task, sweep_subject_exports_task  # noqa: F401


@shared_task(bind=True, max_retries=0)
def run_data_export_task(self, job_id):
    run_export_job(job_id)


@shared_task(bind=True, max_retries=0)
def purge_expired_exports_task(self):
    now = timezone.now()
    retention_jobs = DataExportJob.objects.filter(makerspace_id__in=retention_makerspaces(Makerspace.objects.all()))
    jobs = rbac.scope_for_scheduled_work(DataExportJob.objects.all())
    counts = {"deleted": 0, "skipped": 0}
    stale_started = now - timedelta(seconds=settings.DATA_EXPORT_DEADLINE_SECONDS)
    overdue = overdue_running(retention_jobs, now, stale_started).filter(Q(expires_at__lte=now) | Q(pk__in=jobs.values("pk"))).order_by("deadline_at", "pk")
    attempted = 0
    for job in bounded.page(overdue, "overdue-export-recovery"):
        operation = "expired_data_export_purge" if job.expires_at <= now else "expired_data_export_recovery"
        with (keep_going(operation, job_id=str(job.pk)),
              fanout_tenant_write(job.makerspace_id, operation=operation, counts=counts) as process):
            if process:
                recover_expired_job(retention_jobs.filter(makerspace_id=job.makerspace_id), job.pk)
                attempted += 1
        if attempted == 100 and not bounded.active():
            break

    expired = retention_jobs.filter(expires_at__lte=now).exclude(
        status=DataExportJob.Status.RUNNING,
    ).order_by("expires_at", "pk")
    attempted = 0
    for job in bounded.page(expired, "expired-export-purge"):
        with keep_going("expired_data_export_purge", job_id=str(job.pk)), fanout_tenant_write(
            job.makerspace_id,
            operation="expired_data_export_purge",
            counts=counts,
        ) as should_process:
            if not should_process:
                continue
            done = _purge_expired_job(job, now)
            counts["deleted" if done else "skipped"] += 1
            attempted += 1
            if attempted == 100 and not bounded.active():
                break
    # A frozen, moved or archived space is skipped above, so it is taken here: its file carries the
    # space's keys and personal data (reviews G2-9, G3-2, G3-6). A row an earlier run left behind
    # (file gone, row open) is retired here too.
    closed = (frozen_expired_jobs(now) | archived_expired_jobs(now)
              | closed_stale_running_jobs(now, stale_started))
    for job in bounded.page(closed, "frozen-export-purge"):
        done = False
        with keep_going("frozen_export_purge", closed_is_failure=True, job_id=str(job.pk)):
            done = _purge_frozen_job(job)
        counts["deleted" if done else "skipped"] += 1
    return counts


def frozen_expired_jobs(now):
    """Expired archives under a closed source gate, of every space: a moved one is archived.

    A freeze that is still renewed waits for its switch-over, which needs the job row. A failed run that owns
    the freeze is kept: the freeze sweep ends the freeze through that row.
    """
    gate = "makerspace__source_migration_gate__"
    waiting = Q(**{gate + "state": "quiesced", gate + "lease_expires_at__gt": now})
    return DataExportJob.objects.filter(
        expires_at__lte=now, makerspace__source_migration_gate__isnull=False,
    ).exclude(status=DataExportJob.Status.RUNNING).exclude(**{gate + "state": "open"}).exclude(
        waiting,
    ).exclude(status=DataExportJob.Status.FAILED, **{gate + "owner_id": F("pk")}).order_by("expires_at", "pk")


def archived_expired_jobs(now):
    """Expired archives of archived spaces with no closed source gate: the live scan leaves them out."""
    gate = "makerspace__source_migration_gate__"
    return DataExportJob.objects.filter(
        Q(makerspace__source_migration_gate__isnull=True) | Q(**{gate + "state": "open"}),
        expires_at__lte=now, makerspace__archived_at__isnull=False,
    ).exclude(status=DataExportJob.Status.RUNNING).order_by("expires_at", "pk")


def overdue_running(jobs, now, stale_started):
    """RUNNING rows past the worker's time limit: no run can finish them any more."""
    return jobs.filter(status=DataExportJob.Status.RUNNING).exclude(
        fidelity="SUBJECT", expires_at__gt=now,
    ).filter(
        Q(deadline_at__lte=now)
        | Q(deadline_at__isnull=True, started_at__lte=stale_started)
        | Q(deadline_at__isnull=True, started_at__isnull=True, created_at__lte=stale_started)
    )


def closed_stale_running_jobs(now, stale_started):
    """A crashed worker's row in an archived or moved space, which recovery leaves out.

    In a space still being frozen, the run that owns the freeze is not taken: the freeze sweep finds the dead
    run through this row, ends it and opens the space (``source_gate_sweep``). Another run's row is taken once
    its file has expired and no live freeze waits for its switch-over.
    """
    gate = "makerspace__source_migration_gate__"
    state = gate + "state"
    closing = ("draining", "quiesced")
    archived = Q(makerspace__archived_at__isnull=False) & (
        Q(makerspace__source_migration_gate__isnull=True) | Q(**{state: "open"}))
    return overdue_running(DataExportJob.objects.all(), now, stale_started).filter(
        archived | Q(**{state: "migrated_out"}) | Q(**{state + "__in": closing}, expires_at__lte=now),
    ).exclude(**{state + "__in": closing, gate + "owner_id": F("pk")}).exclude(
        **{state: "quiesced", gate + "lease_expires_at__gt": now},
    ).order_by("expires_at", "pk")


@transaction.atomic
def recover_expired_job(jobs, job_id):
    candidates = jobs.filter(pk=job_id, status=DataExportJob.Status.RUNNING)
    job = lock_audited_rows(candidates, role="write", skip_locked=True).first()
    if job is None or storage.job_deadline(job) > timezone.now():
        return False
    return _fail_job(
        job, DataExportJob.FailureCode.DEADLINE_EXCEEDED,
        gettext("The export worker did not finish before its deadline."),
        queryset=jobs, delete_on_commit=True, cleanup=job.expires_at > timezone.now(),
    )


def _purge_frozen_job(job):
    """Every version of the file, then the row and its audit entry, as source housekeeping."""
    with storage.export_object_lock(job.object_key, blocking=False) as acquired:
        if not acquired:
            return False  # another worker holds the file; the next run sees the row again
        _delete_or_fail(job.object_key)
        with tenant_context(job.makerspace_id, label="expired_data_export_purge"):
            return _retire_export(DataExportJob.objects.all(), job.pk, role="lock_only")


def _purge_expired_job(job, now):
    with storage.export_object_lock(job.object_key, blocking=False) as acquired:
        if not acquired:
            return False
        jobs = DataExportJob.objects.filter(makerspace_id__in=retention_makerspaces(
            Makerspace.objects.filter(pk=job.makerspace_id),
        ))
        with transaction.atomic():
            lock_makerspaces((job.makerspace_id,), role="write")
            locked = jobs.select_for_update(skip_locked=True).filter(
                pk=job.pk, expires_at__lte=now,
            ).exclude(status=DataExportJob.Status.RUNNING).first()
            if locked is None:
                return False
            if locked.status == DataExportJob.Status.PENDING:
                _fail_job(
                    locked, DataExportJob.FailureCode.DEADLINE_EXCEEDED,
                    gettext("The export expired before it could start."), queryset=jobs,
                )
        _delete_or_fail(locked.object_key)
        return _retire_export(jobs, locked.pk)


def _delete_or_fail(object_key):
    """A file the storage did not delete keeps its row, and the run says it failed."""
    if not storage.delete_object(object_key):
        raise storage.ExportStorageError("The expired export file was not deleted.")


@transaction.atomic
def _retire_export(jobs, job_id, *, role="write"):
    seed = jobs.filter(pk=job_id).first()
    if seed is None:
        return False
    space = lock_makerspace(seed.makerspace_id, role=role, no_key=True)
    locked = jobs.select_for_update(of=("self",)).filter(pk=job_id, makerspace=space).first()
    if locked is None:
        return False
    before = space.storage_bytes_used
    # The row is locked above. A second write admission would be refused by a moved space's gate.
    release_storage_locked(space, locked.accounted_size_bytes)
    space.refresh_from_db(fields=("storage_bytes_used",))
    audit.record(None, "data_export.expired", makerspace=space, target=locked, meta={
        "status": locked.status,
        "storage_bytes_before": before,
        "storage_bytes_after": space.storage_bytes_used,
        "storage_bytes_released": before - space.storage_bytes_used,
    })
    locked._archive_released = True
    locked.delete()
    return True
