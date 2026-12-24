"""Delete the files of a dead import, and only of a dead one.

``--retry`` can bring a failed import back while a cleanup that selected it earlier is still
working. Both therefore take the import's run lock, and the status is read again under it, right
before anything is deleted. A caller that already holds the lock calls ``rollback_import_objects``.
"""

from django.utils import timezone

from . import target_state
from .import_run_lock import import_run_lock
from .models_import_job import TenantImportJob
from .object_import import rollback_import_objects

Status = TenantImportJob.Status
DEAD_SPACES = (target_state.IMPORTING, target_state.ABORTED)


def rollback_dead_import(job_id, *, now=None):
    """Whether the files were rolled back; False when a run owns the import or it is alive again."""
    with import_run_lock(job_id) as lock:
        if not lock.acquired:
            return False
        job = TenantImportJob.objects.select_related("target_makerspace", "actor").filter(pk=job_id).first()
        if job is None or not _is_dead(job, now or timezone.now()):
            return False
        rollback_import_objects(job)
        return True


def _is_dead(job, now):
    space = job.target_makerspace
    if space is not None and space.lifecycle_state not in DEAD_SPACES:
        return False
    if job.status in (Status.FAILED, Status.ABANDONED):
        return True
    return (
        space is not None and job.expires_at <= now
        and job.status not in (Status.MATERIALIZING, Status.FINALIZING)
    )
