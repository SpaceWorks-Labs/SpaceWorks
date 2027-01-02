"""Round 15 lane B shard 01 (decisions 760, 898): Celery tasks that only RUN several already-proven sweeps (reviewed ``composite`` adapter).

The Beat reference of each task is credited by ``derive_family`` once its task function has this static proof.

* ``makerspaces.tasks.cleanup_public_page_assets_task``     reconcile purge receipts, sweep upload reservations, then sweep public-page assets
* ``operations.tasks_reminders.run_reminder_sweep_task``    ``resume_broadcasts`` (not a time-bearing census operation) then ``run_reminder_sweep`` (proven)
* ``tenant_migration.tasks.resume_expired_finalizing_import_jobs_task``  finalizing + stale-pending + stalled-materialization sweeps (all three proven in qz shard 05); returns their SUM
"""
from tests.census.round11_r15b_world_census_D04 import composite

_T = "apps/tenant_migration/tasks.py::resume_expired_finalizing_import_jobs_task"
_JC = "apps/tenant_migration/import_job_cleanup.py"
CASES = {
    "apps/makerspaces/tasks.py::cleanup_public_page_assets_task": composite(
        "apps/makerspaces/tasks.py::cleanup_public_page_assets_task",
        (("apps.makerspaces.purge_object_receipts", "reconcile_purge_objects",
          "apps/makerspaces/purge_object_receipts.py::reconcile_purge_objects"),
         ("apps.makerspaces.storage_reservation_cleanup", "sweep", "apps/makerspaces/storage_reservation_cleanup.py::sweep"),
         ("apps.makerspaces.public_page_asset_cleanup", "sweep", "apps/makerspaces/public_page_asset_cleanup.py::sweep")),
        expect=lambda result: result == 3),
    "apps/operations/tasks_reminders.py::run_reminder_sweep_task": composite(
        "apps/operations/tasks_reminders.py::run_reminder_sweep_task",
        (("apps.integrations.broadcasts_worker", "resume_broadcasts", None),
         ("apps.maintenance.repairs.dispatch_sweep", "fail_unsent_messages", None),  # 8ef37304f; its own clock
         ("apps.operations.tasks_reminders", "run_reminder_sweep", "apps/operations/reminder_sweeper.py::run_reminder_sweep")),
        expect=lambda result: result == 3),
    _T: composite(
        _T,
        (("apps.tenant_migration.selfhost_move_recovery", "fail_interrupted_selfhost_move_exports",
          "apps/tenant_migration/selfhost_move_recovery.py::fail_interrupted_selfhost_move_exports"),
         ("apps.tenant_migration.source_gate_sweep", "release_interrupted_freezes",
          "apps/tenant_migration/source_gate_sweep.py::release_interrupted_freezes"),
         ("apps.tenant_migration.tasks", "resume_expired_finalizing_import_jobs", _JC + "::resume_expired_finalizing_import_jobs"),
         ("apps.tenant_migration.tasks", "resume_stale_pending_import_jobs", _JC + "::resume_stale_pending_import_jobs"),
         ("apps.tenant_migration.tasks", "resume_stalled_materializations", _JC + "::resume_stalled_materializations")),
        expect=lambda result: result == 12),  # the two clean-up steps run first and are not counted
}
