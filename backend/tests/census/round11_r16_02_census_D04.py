"""Round 16 shard 02 (decisions 760, 898): backup Celery tasks that only forward to ONE-to-three already-proven or clock-free services (reviewed ``composite`` adapter).

Each task is credited only while, re-derived from the CURRENT source on every run, its body names no clock and every callee runs exactly once
(see ``round11_r15b_world_census_D04.composite``). The callees are not time-bearing census operations (their reviewed non-temporal exemption is re-verified every run) or are not census operations at all,
so no callee needs a boundary proof of its own.

* ``tasks.run_backup_archive_task``  build, ready-notice, offsite dispatch (deployment scope) - ``tasks.scheduled_space_backups_task``  ``run_due_space_backups``
* ``tasks.cleanup_expired_restore_rollbacks_task``  rollback-object cleanup - ``tasks.reconcile_backup_artifacts_task``  artifact reconciliation - ``tasks.reencrypt_archives_task``  one re-encryption batch
* ``tasks.run_restore_drill_task``  one due drill (returns its outcome)
* ``tasks_offsite.rehydrate_backup_archive_task`` / ``tasks_space_keys.space_archive_key_task``  forward their arguments
* ``tasks_space_restore.run_space_restore_apply_task`` / ``run_space_restore_preview_task``  report whether the operation reached its terminal stage
"""
from types import SimpleNamespace as NS

from tests.census.round11_r15b_world_census_D04 import composite

_B = "apps/backup/"


def _one(task_key, module, attr, census_key, *, args=(), returns=None, expect=None):
    return composite(task_key, ((module, attr, census_key),), args=args, returns=returns,
                     expect=expect or (lambda result: result == 1))


_RUNNER = "apps.backup.space_restore_runner"
_BUILD = composite(
    _B + "tasks.py::run_backup_archive_task",
    (("apps.backup.tasks", "run_archive", None), ("apps.backup.operator_notice", "notify_archive_ready", None),
     ("apps.backup.tasks", "dispatch_offsite_push", None)),
    args=(1,), returns=NS(status="available", scope="deployment"), expect=lambda result: result is True)


def _build_waiting_archive(scenario, patch):
    """The task announces only an archive that was still waiting when it began."""
    from apps.backup.models import BackupArchive

    def waiting(**wanted):
        assert wanted == {"pk": 1, "status": BackupArchive.Status.PENDING}, wanted
        return NS(exists=lambda: True)
    patch.setattr(BackupArchive, "objects", NS(filter=waiting))
    _BUILD(scenario, patch)


CASES = {
    _B + "tasks.py::run_backup_archive_task": _build_waiting_archive,
    _B + "tasks.py::scheduled_space_backups_task": _one(
        _B + "tasks.py::scheduled_space_backups_task", "apps.backup.space_backup_schedule", "run_due_space_backups",
        None),
    _B + "tasks.py::cleanup_expired_restore_rollbacks_task": _one(
        _B + "tasks.py::cleanup_expired_restore_rollbacks_task", "apps.backup.tasks", "cleanup_expired_rollback_objects",
        None),
    _B + "tasks.py::reconcile_backup_artifacts_task": _one(
        _B + "tasks.py::reconcile_backup_artifacts_task", "apps.backup.tasks", "reconcile_artifact_uploads", None),
    _B + "tasks.py::reencrypt_archives_task": _one(
        _B + "tasks.py::reencrypt_archives_task", "apps.backup.archive_reencrypt", "run_requested_reencryption", None),
    _B + "tasks.py::run_restore_drill_task": _one(
        _B + "tasks.py::run_restore_drill_task", "apps.backup.restore_drill", "run_due_drill",
        None, returns=NS(outcome="passed"), expect=lambda result: result == "passed"),
    _B + "tasks_offsite.py::rehydrate_backup_archive_task": _one(
        _B + "tasks_offsite.py::rehydrate_backup_archive_task", "apps.backup.offsite_restore", "rehydrate_archive", None,
        args=("archive", "destination")),
    _B + "tasks_space_keys.py::space_archive_key_task": _one(
        _B + "tasks_space_keys.py::space_archive_key_task", "apps.backup.space_archive_keys", "run", None,
        args=("archive", "purge", 7)),
    _B + "tasks_space_restore.py::run_space_restore_apply_task": _one(
        _B + "tasks_space_restore.py::run_space_restore_apply_task", _RUNNER, "run_apply",
        None, args=(1,), returns=NS(stage="completed"), expect=lambda result: result is True),
    _B + "tasks_space_restore.py::run_space_restore_preview_task": _one(
        _B + "tasks_space_restore.py::run_space_restore_preview_task", _RUNNER, "run_preview",
        None, args=(1,), returns=NS(stage="preview_ready"), expect=lambda result: result is True),
}
