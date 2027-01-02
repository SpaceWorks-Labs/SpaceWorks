"""Every scheduled job runs in every kind of deployment, or is left out here with a reason.

The host scheduler reads CELERY_BEAT_SCHEDULE; managed and free deployments, and the cron command, run
only the catalogue. A job in the first list alone never runs there (aud-docs-dev-r2 F10: the space-move
sweep was missing, so a space whose export died stayed frozen).
"""
import pytest
from django.conf import settings as live

from apps.operations.cloud_jobs.adapters import install
from apps.operations.cloud_jobs.catalog import periodic_catalog
from apps.operations.cloud_jobs.contracts import chunk_for

# (mode, profile) -> {task path: why this deployment does not run it}
LEFT_OUT = {
    ("host", "full"): {},
    ("managed", "full"): {},
    ("managed", "free"): {
        "apps.backup.tasks.scheduled_deployment_backup_task":
            "a whole-deployment backup does not fit a bounded tick; the database provider makes it",
    },
}
SWEEP = "apps.tenant_migration.tasks.sweep_tenant_migration_artifacts_task"


def _runs(settings, mode, profile):
    settings.SPACEWORKS_DEPLOYMENT_MODE, settings.SPACEWORKS_DEPLOYMENT_PROFILE = mode, profile
    return {task.path: task for task in periodic_catalog(programmes=(), tombstones=())
            if profile != "free" or task.free_policy != "disabled_in_free_profile"}


@pytest.mark.parametrize("mode, profile", list(LEFT_OUT))
def test_every_host_job_is_in_the_catalogue_or_left_out_with_a_reason(settings, mode, profile):
    host_jobs = {entry["task"] for entry in live.CELERY_BEAT_SCHEDULE.values()}
    runs, left_out = _runs(settings, mode, profile), LEFT_OUT[mode, profile]
    missing = sorted(host_jobs - set(runs) - set(left_out))
    assert not missing, f"add {missing} to LEGACY_ENTRIES in cloud_jobs/catalog.py, or to LEFT_OUT with a reason"
    assert not set(left_out) & set(runs), "a job listed as left out does run; remove it from LEFT_OUT"
    assert all(left_out.values())


def test_the_free_tick_can_run_the_space_move_sweep_and_a_tombstone_keeps_it(settings):
    task = _runs(settings, "managed", "free")[SWEEP]
    install()
    assert chunk_for(task.key) is not None
    assert SWEEP in {t.path for t in periodic_catalog(programmes=(), tombstones=("tenant_migration",))}
