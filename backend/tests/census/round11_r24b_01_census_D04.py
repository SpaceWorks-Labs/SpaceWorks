"""Round 24B shard 01 (decisions 627, 760, 996): backup ledger / offsite journal / run stamps are ELAPSED instants (the call clock), never a tenant day.

Every function below stores ``timezone.now()``; each check builds a fresh row and asserts the stored column equals the frozen clock at ``end - 1us`` / ``end`` / ``end + 1us``.

* ``artifact_ledger.mark_staging_verified`` / ``mark_final_verified`` / ``mark_failed`` / ``mark_managed_bytes_deleted``  the verification / failure / deletion instants
* ``offsite_retention._mark_deleted`` (``deleted_at``), ``offsite_reverify._requeue`` (``next_attempt_at``), ``offsite_push.push_due_uploads`` (claims a pending upload from ``next_attempt_at <= now``)
* ``restore_drill._record`` (``finished_at``), ``runs.open_run`` (``cohort_at``), ``services_runs._fail_run`` / ``_fail_stale_runs`` / ``_finalize_scheduled_run``
* ``services_offsite.retire_destination`` (``retired_at``), ``recovery.acknowledge_quarantine`` (``acknowledged_at``), ``space_archive_keys._set`` (the cached ``updated_at``)
"""
from types import SimpleNamespace as NS
from uuid import uuid4

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r16_04_census_D04 import upload
from tests.census.round11_r24b_world_census_D04 import DAY, edges, fill, freeze, key, mk_world, reread, stamps


def ledger(state):
    def build(case, end):
        from apps.backup.models import BackupArtifactLedger
        facts = {"final_verified_at": case.now, "final_verified_size_bytes": 1, "final_verified_sha256": "ab" * 32,
                 "promoted_at": case.now} if state == "available" else {}
        return fill(BackupArtifactLedger, {}, state=state, **facts)
    return build


def _noop_hooks(case, patch):
    patch.setattr("apps.integrations.operation_failure_hooks.backup", lambda run: None)


def run(status):
    def build(case, end):
        from apps.backup.models import BackupRun
        return fill(BackupRun, {}, holder=uuid4(), cohort_at=case.now, flag_snapshot={}, status=status)
    return build


def push_due(invoke, case, patch):
    from apps.backup import offsite_push
    from apps.backup.models import BackupDestinationUpload as Upload
    end, probes = edges(case)
    patch.setattr(offsite_push, "_push_one", lambda upload_id, holder: None)
    for at, due in zip(probes, (False, True, True), strict=True):
        row = upload(case, state=Upload.State.PENDING, next_attempt_at=end)
        freeze(patch, at)
        invoke(10)
        assert (Upload.objects.get(pk=row.pk).state == Upload.State.UPLOADING) is due, (case.name, at)


def open_run(invoke, case, patch):
    from apps.backup.models import BackupRun
    end, probes = edges(case)
    mk_world(case)
    for at in probes:
        freeze(patch, at)
        opened = invoke()
        assert opened.cohort_at == at, (case.name, at)
        BackupRun.objects.filter(pk=opened.pk).update(status="failed", finished_at=at, failure_detail="census")


def finalize_scheduled(invoke, case, patch):
    from apps.backup.models import BackupRun, PlatformBackupSettings
    end, probes = edges(case)
    _noop_hooks(case, patch)
    PlatformBackupSettings.objects.update_or_create(pk=1, defaults={})
    for at in probes:
        row = run("running")(case, end)
        freeze(patch, at)
        done = invoke(row)
        assert done.status == BackupRun.Status.COMPLETE and done.finished_at == at, (case.name, at)
        assert PlatformBackupSettings.objects.get(pk=1).last_success_at == at, (case.name, at)


def fail_stale(invoke, case, patch):
    from apps.backup import services_runs
    patch.setattr(services_runs, "_release_lease", lambda holder: None)
    _noop_hooks(case, patch)
    end, probes = edges(case)
    for at in probes:
        row = run("running")(case, end)
        freeze(patch, at)
        invoke()
        assert reread("apps.backup.models.BackupRun", "finished_at")(row) == at, (case.name, at)


def acknowledge(invoke, case, patch):
    from apps.accounts.models import User
    from apps.backup.models import DeploymentRecoveryState
    from apps.backup.recovery import RESIDUAL_RISK
    end, probes = edges(case)
    actor = User.objects.create_superuser(username="r24b-" + uuid4().hex[:8], password=None)
    for at in probes:
        DeploymentRecoveryState.objects.update_or_create(pk=1, defaults={
            "mode": DeploymentRecoveryState.Mode.QUARANTINED, "recovery_principal": actor, "acknowledged_at": None})
        freeze(patch, at)
        invoke(actor, RESIDUAL_RISK)
        assert DeploymentRecoveryState.objects.get(pk=1).acknowledged_at == at, (case.name, at)


def archive_key_job(invoke, case, patch):
    from apps.backup import space_archive_keys as module
    end, probes = edges(case)
    for at in probes:
        archive_id = uuid4()
        freeze(patch, at)
        invoke(archive_id, "reencrypt", "queued")
        assert module.job_state(archive_id)["updated_at"] == at.isoformat(), (case.name, at)


def drill_row(case, end):
    from apps.backup.models import BackupArchive
    world = mk_world(case)
    return fill(BackupArchive, world.ctx, scope="makerspace", makerspace=world.space, status="available", expires_at=end + 3650 * DAY)


def drill_read(row):
    from apps.backup.models import RestoreDrillReport
    return RestoreDrillReport.objects.filter(archive_id_snapshot=row.pk).latest("pk").finished_at


def retire_row(case, end):
    from apps.backup.models import BackupDestination
    return NS(pk=fill(BackupDestination, {}).pk, actor=mk_world(case).actor)


def verified_upload(case, end):
    from apps.backup.models import BackupArchive
    source = fill(BackupArchive, {}, scope="deployment", status="available", expires_at=end + 400 * DAY, completed_at=case.now,
                  archive_sha256="ab" * 32, size_bytes=5)  # a lost copy is queued again only while its source is usable
    return upload(case, state="bytes_verified", archive_id_snapshot=source.pk, verified_size_bytes=1, verified_at=case.now, next_attempt_at=case.now - DAY)


_L, _P, _RD, _R, _SR, _SO, _REC, _AK = ("backup.artifact_ledger", "backup.offsite_retention", "backup.restore_drill", "backup.runs",
                                        "backup.services_runs", "backup.services_offsite", "backup.recovery", "backup.space_archive_keys")
_RV, _PU = "backup.offsite_reverify", "backup.offsite_push"
_LED, _UP, _RUN = "apps.backup.models.BackupArtifactLedger", "apps.backup.models.BackupDestinationUpload", "apps.backup.models.BackupRun"
CASES = {
    key(_L, "mark_staging_verified"): stamps(key(_L, "mark_staging_verified"), ledger("pending"),
                                             lambda invoke, row, at: invoke(row.pk, 5, "ab" * 32), reread(_LED, "staging_verified_at")),
    key(_L, "mark_final_verified"): stamps(key(_L, "mark_final_verified"), ledger("pending"),
                                           lambda invoke, row, at: invoke(row.pk, 5, "ab" * 32), reread(_LED, "final_verified_at")),
    key(_L, "mark_failed"): stamps(key(_L, "mark_failed"), ledger("pending"), lambda invoke, row, at: invoke(row.pk, "census"),
                                   reread(_LED, "failed_at")),
    key(_L, "mark_managed_bytes_deleted"): stamps(key(_L, "mark_managed_bytes_deleted"), ledger("available"),
                                                  lambda invoke, row, at: invoke(row.pk), reread(_LED, "bytes_deleted_at")),
    key(_P, "_mark_deleted"): stamps(key(_P, "_mark_deleted"), verified_upload, lambda invoke, row, at: invoke(row.pk), reread(_UP, "deleted_at")),
    key(_RV, "_requeue"): stamps(key(_RV, "_requeue"), verified_upload, lambda invoke, row, at: invoke(row.pk, "census"), reread(_UP, "next_attempt_at")),
    key(_PU, "push_due_uploads"): callable_case(key(_PU, "push_due_uploads"), push_due),
    key(_RD, "_record"): stamps(key(_RD, "_record"), drill_row, lambda invoke, row, at: invoke(row, at, {"row_total": 1}, None, None), drill_read),
    key(_R, "open_run"): callable_case(key(_R, "open_run"), open_run),
    key(_SR, "_fail_run"): stamps(key(_SR, "_fail_run"), run("running"), lambda invoke, row, at: invoke(row, "census failure"),
                                  reread(_RUN, "finished_at"), setup=_noop_hooks),
    key(_SR, "_fail_stale_runs"): callable_case(key(_SR, "_fail_stale_runs"), fail_stale),
    key(_SR, "_finalize_scheduled_run"): callable_case(key(_SR, "_finalize_scheduled_run"), finalize_scheduled),
    key(_SO, "retire_destination"): stamps(key(_SO, "retire_destination"), retire_row, lambda invoke, row, at: invoke(row.pk, row.actor),
                                           reread("apps.backup.models.BackupDestination", "retired_at")),
    key(_REC, "acknowledge_quarantine"): callable_case(key(_REC, "acknowledge_quarantine"), acknowledge),
    key(_AK, "_set"): callable_case(key(_AK, "_set"), archive_key_job),
}
DATABASE_CASES = set(CASES) - {key(_AK, "_set")}
