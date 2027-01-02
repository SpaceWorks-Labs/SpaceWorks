"""Round 16 shard 13 (decisions 760, 898): backup run / archive completion stamps, offsite rehydration admission and the stale space-restore sweep.

Each check freezes ``timezone.now`` at ``end - 1us``, ``end``, ``end + 1us`` (``end`` = the scenario day's New York end) over FRESH rows:

* ``runs.finalize_run``  ``finished_at`` is the instant of the call (a run with no coverage obligations completes)
* ``services_archives._commit_archive_available``  ``completed_at`` is the call instant; an archive with no expiry keeps ``retention_days`` elapsed days from it (an on-demand archive)
* ``offsite_restore.validate_rehydration``  an archive is rehydratable while ``expires_at > now``; at the expiry instant admission is refused with the expiry reason
* ``tasks_space_restore.resume_space_restores_task``  a space restore stuck preparing is failed once ``updated_at < now - 30 min`` (strict), one stuck restoring once ``applied_at < now - 2 h`` (strict),
  a queued one is previewed once ``created_at < now - 2 min`` (strict)
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from django.core.exceptions import ValidationError
from rest_framework.exceptions import ValidationError as DrfValidationError

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import freeze, liveness, make
from tests.census.scenarios_census_D04 import EDGE, key

HOUR, DAY, LONG = timedelta(hours=1), timedelta(days=1), timedelta(days=3650)


def edges(case):
    end = case.bounds[1]
    return end, (end - EDGE, end, end + EDGE)


def finalize(invoke, case, patch):
    from apps.backup.models import BackupRun
    end, probes = edges(case)
    for at in probes:
        holder = uuid4()
        run = fill(BackupRun, {}, holder=holder, cohort_at=case.now, flag_snapshot={}, status="running")
        freeze(patch, at)
        done = invoke(run)
        assert done.finished_at == at and done.status == BackupRun.Status.COMPLETE, (case.name, at)


def commit(invoke, case, patch):
    from apps.backup.models import BackupArchive, PlatformBackupSettings
    end, probes = edges(case)
    patch.setattr("apps.integrations.operation_failure_hooks.backup", lambda archive: None)
    days = PlatformBackupSettings.load().retention_days
    for at in probes:
        holder = uuid4()
        row = fill(BackupArchive, {}, scope="deployment", status="promoting", build_holder=holder, trigger="on_demand")
        freeze(patch, at)
        assert invoke(row.pk, holder, {"format": "census"}, 5, "ab" * 32) is True, (case.name, at)
        row.refresh_from_db()
        assert row.status == BackupArchive.Status.AVAILABLE and row.completed_at == at, (case.name, at)
        assert row.expires_at == at + timedelta(days=days), (case.name, at)


def rehydrate(invoke, case, patch):
    from apps.backup.models import BackupDestination
    from apps.backup.models import BackupArchive
    end, probes = edges(case)
    for at, live in zip(probes, (True, False, False), strict=True):
        destination = fill(BackupDestination, {})
        archive = fill(BackupArchive, {}, scope="deployment", status="available", expires_at=end, completed_at=case.now)
        # The newest good archive outlives its expiry (decision 2202), so the expiry rule shows on a superseded one.
        fill(BackupArchive, {}, scope="deployment", status="available", expires_at=end + LONG, completed_at=case.now + DAY)
        freeze(patch, at)
        try:
            invoke(archive, destination)
            reason = ""
        except (ValidationError, DrfValidationError) as error:
            reason = str(error.detail if hasattr(error, "detail") else error.messages)
        assert ("unexpired archive" not in reason) is live, (case.name, at, reason)
        assert ("holds no verified copy" in reason) is live, (case.name, at, reason)


_OP = "apps.backup.models.MakerspaceRestoreOperation"


def _stuck(stage, field, **extra):
    return make(_OP, field, stage=stage, **extra)


def _resume(target):
    def call(invoke, tenant, at, row):
        seen = []
        with (mock.patch("apps.backup.space_restore_services.fail", lambda pk, *args: seen.append(pk)),
              mock.patch("apps.backup.space_restore_runner.run_preview", lambda pk: seen.append(pk) or True),
              mock.patch("apps.backup.space_restore_runner.run_apply", lambda pk: seen.append(pk) or True)):
            invoke()
        return set(seen)
    return call


def resume_checks():
    return ((_stuck("staging", "updated_at"), "due_lt", timedelta(minutes=30)),
            (_stuck("applying", "applied_at"), "due_lt", 2 * HOUR),
            (_stuck("requested", "created_at"), "due_lt", timedelta(minutes=2)))


_FINALIZE, _COMMIT, _REHYDRATE = key("backup.runs", "finalize_run"), key("backup.services_archives", "_commit_archive_available"), \
    key("backup.offsite_restore", "validate_rehydration")
_RESUME = key("backup.tasks_space_restore", "resume_space_restores_task")
CASES = {
    _FINALIZE: callable_case(_FINALIZE, finalize),
    _COMMIT: callable_case(_COMMIT, commit),
    _REHYDRATE: callable_case(_REHYDRATE, rehydrate),
    _RESUME: liveness(_RESUME, resume_checks(), _resume(None), scoped=False),
}
DATABASE_CASES = set(CASES)


# The function no longer reads a clock, so its key is not a registry case; the proof still runs
# (test_moved_time_rules_de_census_D04).
MOVED_CASES = {operation: CASES.pop(operation) for operation in (
    "apps/backup/offsite_restore.py::validate_rehydration",  # the expiry rule is backup.retention.is_usable
)}
MOVED_DATABASE = set(MOVED_CASES) & set(globals().get("DATABASE_CASES", ()))
DATABASE_CASES = set(globals().get("DATABASE_CASES", ())) - set(MOVED_CASES)
