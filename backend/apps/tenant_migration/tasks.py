import logging

from celery import shared_task

from apps.tenant_migration.import_job_cleanup import (
    resume_stalled_materializations,
    resume_stale_pending_import_jobs,
)
from apps.tenant_migration.services_import_job import (
    cleanup_abandoned_import_objects,
    cleanup_expired_import_jobs,
    resume_expired_finalizing_import_jobs,
    run_import_job,
)
from apps.tenant_migration.services_import_staging import stage_import_job
from apps.tenant_migration.services_export_job import run_migration_export_job
from apps.tenant_migration.tenant_dump_cleanup import (
    cleanup_refused_tenant_dump_artifacts,
)
from apps.operations.sweep_isolation import note_failure

logger = logging.getLogger(__name__)


@shared_task(name="apps.tenant_migration.tasks.sweep_tenant_migration_artifacts_task")
def sweep_tenant_migration_artifacts_task():
    from .selfhost_move import sweep_selfhost_move_artifacts
    from .selfhost_move_recovery import fail_interrupted_selfhost_move_exports
    from .source_gate_sweep import release_interrupted_freezes
    from .tenant_dump_database_cleanup import sweep_stale_databases
    from .tenant_dump_staging import sweep_stale_staging

    removed = 0
    for sweep in (sweep_stale_staging, sweep_stale_databases, fail_interrupted_selfhost_move_exports,
                  release_interrupted_freezes, sweep_selfhost_move_artifacts):
        try:
            removed += sweep()
        except Exception as exc:
            note_failure("tenant_migration.sweep_tenant_migration_artifacts_task", exc)
            logger.warning("tenant_migration_artifact_sweep_failed", extra={
                "sweep": sweep.__name__, "exception_type": type(exc).__name__,
            })
    return removed

@shared_task(name="apps.tenant_migration.tasks.cleanup_expired_import_jobs_task")
def cleanup_expired_import_jobs_task():
    return cleanup_expired_import_jobs()


@shared_task(name="apps.tenant_migration.tasks.cleanup_abandoned_import_objects_task")
def cleanup_abandoned_import_objects_task():
    return cleanup_abandoned_import_objects()


@shared_task(name="apps.tenant_migration.tasks.cleanup_refused_tenant_dump_artifacts_task")
def cleanup_refused_tenant_dump_artifacts_task():
    return cleanup_refused_tenant_dump_artifacts()


@shared_task(name="apps.tenant_migration.tasks.resume_expired_finalizing_import_jobs_task")
def resume_expired_finalizing_import_jobs_task():
    from .selfhost_move_recovery import fail_interrupted_selfhost_move_exports
    from .source_gate_sweep import release_interrupted_freezes

    # A killed export leaves its space frozen: look every few minutes, not only at night (review G2-14).
    # The move is failed first, its freeze ends only then (review G3-4); one failing step skips no other.
    for step in (fail_interrupted_selfhost_move_exports, release_interrupted_freezes):
        try:
            step()
        except Exception as exc:
            note_failure("tenant_migration.resume_expired_finalizing_import_jobs_task", exc)
            logger.warning("tenant_migration_freeze_release_failed", extra={"exception_type": type(exc).__name__})
    return (
        resume_expired_finalizing_import_jobs()
        + resume_stale_pending_import_jobs()
        + resume_stalled_materializations()
    )


@shared_task(name="apps.tenant_migration.tasks.run_migration_export_job_task")
def run_migration_export_job_task(job_id):
    return run_migration_export_job(job_id)


@shared_task(name="apps.tenant_migration.tasks.run_import_job_task")
def run_import_job_task(job_id, actor_id, target_identity=None):
    return run_import_job(job_id, actor_id=actor_id, target_identity=target_identity)


@shared_task(name="apps.tenant_migration.tasks.stage_import_job_task")
def stage_import_job_task(job_id, actor_id):
    job = stage_import_job(job_id, actor_id=actor_id)
    return job.status if job is not None else None


@shared_task(name="apps.tenant_migration.tasks.run_selfhost_move_export_task")
def run_selfhost_move_export_task(move_id, recipient, actor_id, attempt=None):
    """Release 2 L11: the superadmin-run PORTABLE export of a self-host move (#128 C-23)."""
    from apps.tenant_migration.selfhost_move import run_export
    from apps.tenant_migration.selfhost_move_heartbeat import exporting_heartbeat

    with exporting_heartbeat(move_id, attempt):
        move = run_export(move_id, recipient, actor_id, attempt)
    return str(move.status) if move is not None else None
