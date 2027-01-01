"""Lot E, shard 05: space-control and space-move limits, no database."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from django.db.models import Q

from tests.census.ad_common_census_D04 import DAY, freeze, register
from tests.census.r40de_rows_census_D04 import ATOMIC, Rows, no_transactions
from tests.census.scenarios_census_D04 import EDGE

SECOND = timedelta(seconds=1)


def _around(case):
    end = case.bounds[1]
    return end - EDGE, end, end + EDGE


def _drain(seen):
    def pick(_result):
        got = list(seen)
        seen.clear()
        return got
    return pick


def announcement_send(case, patch):
    """An announcement's mail starts only while it is still live: it has ended from its end instant."""
    from apps.space_controls import announcements
    no_transactions(patch)
    end = case.bounds[1]
    for ends_at, live in ((end - EDGE, False), (end, False), (end + EDGE, True)):
        row = NS(pk=1, cancelled_at=None, starts_at=end - DAY, ends_at=ends_at, email_sent_at=None,
                 email_skipped_at=None, email_failed_count=0, email_pending=False, email_retry_requested=False,
                 save=lambda **k: None)
        patch.setattr(announcements.A, "objects", Rows([row]))
        patch.setattr(announcements, "_recipients", lambda row: {})
        patch.setattr(announcements.claims, "claim", lambda *a, **k: ["new"])
        patch.setattr(announcements.claims, "stuck", lambda *a: [])
        patch.setattr(announcements.audit, "record", lambda *a, **k: None)
        wanted = (row, ["new"], True) if live else (None, [], False)

        def pick(result, row=row):
            return result, row.email_skipped_at

        yield (1, end), {}, (wanted, None if live else end), pick


def held_mail(case, patch):
    """Everything retired by an archive is stamped with one instant; another space's mail is left."""
    from apps.integrations.models import EmailLog
    from apps.space_controls import held_mail as held
    seen = []
    patch.setattr(held, "_retry_waits", lambda now: seen.append(now) or Q(pk=-1))
    patch.setattr(held, "_settled", lambda space: [])
    patch.setattr(held.audit, "record", lambda *a, **k: None)
    for at in _around(case):
        freeze(patch, at)

        def mail(pk, space):
            return NS(pk=pk, makerspace_id=space, status=EmailLog.Status.PENDING, email_retryable=True,
                      updated_at=None)

        own, other = mail(1, 123), mail(2, 999)
        patch.setattr(EmailLog, "objects", Rows([own, other]))
        seen.clear()

        def pick(result, own=own, other=other):
            return result, list(seen), own.updated_at, other.updated_at

        yield (case.space(), "actor"), {}, (1, [at], at, None), pick


def unknown_mail(case, patch):
    """A send with no result is closed once it is as old as the task's hard limit plus the buffer."""
    from apps.integrations.smtp_validation import SENDING_CLAIM_STALE_BUFFER_SECONDS
    assert SENDING_CLAIM_STALE_BUFFER_SECONDS == 5  # the length itself: a changed number fails
    from apps.integrations.models import EmailLog
    from apps.integrations.smtp_validation import SENDING_CLAIM_STALE_BUFFER_SECONDS, email_task_hard_limit
    from apps.space_controls import held_mail as held
    patch.setattr(held.audit, "record", lambda *a, **k: None)
    age = timedelta(seconds=email_task_hard_limit() + SENDING_CLAIM_STALE_BUFFER_SECONDS)
    end = case.bounds[1]
    freeze(patch, end)
    for updated, space, closed in ((end - age - EDGE, 123, 1), (end - age, 123, 1), (end - age + EDGE, 123, 0),
                                   (end - age - DAY, 999, 0)):
        patch.setattr(EmailLog, "objects", Rows([NS(makerspace_id=space, status=EmailLog.Status.SENDING,
                                                    updated_at=updated)]))
        yield (case.space(), "actor"), {}, closed, None


def held_notices(case, patch):
    """Both kinds of waiting notice are retired at one instant."""
    from apps.space_controls import held_notices as held
    seen = []
    patch.setattr(held, "_envelopes", lambda space, now: seen.append(now) or 1)
    patch.setattr(held, "_room_messages", lambda space, now: seen.append(now) or 2)
    patch.setattr(held, "_browser_wakeups", lambda space: None)
    patch.setattr(held.audit, "record", lambda *a, **k: None)
    for at in _around(case):
        freeze(patch, at)

        def pick(result):
            return result, _drain(seen)(result)

        yield ("space", "actor"), {}, (3, [at, at]), pick


def reminder_window(case, patch):
    """A threshold is due while its date is ahead of now and at most that many days away."""
    from apps.space_controls.schedule_mail import reminder_filter
    now = case.bounds[1]

    def row(pk, archive_on=None, purge_due_at=None, sent=()):
        return NS(pk=pk, archive_on=archive_on, purge_due_at=purge_due_at, reminders_sent=list(sent))

    archive, purge = timedelta(days=7), timedelta(days=30)
    rows = Rows([
        row(1, now + archive - EDGE), row(2, now + archive), row(3, now + archive + EDGE),
        row(4, now - EDGE), row(5, now), row(6, now + EDGE),
        row(7, purge_due_at=now + purge - EDGE), row(8, purge_due_at=now + purge),
        row(9, purge_due_at=now + purge + EDGE), row(10, purge_due_at=now),
        row(11, now + archive, sent=["archive:7", "archive:1"]),
        row(12, now + 2 * DAY, purge_due_at=None, sent=["archive:7"])])
    yield (now,), {}, [1, 2, 6, 7, 8], lambda q: [r.pk for r in rows.filter(q)]


def finalization_count(case, patch):
    from apps.tenant_migration import finalization_retry as retry
    patch.setattr(retry, "close_old_connections", lambda: None)
    status = retry.TenantImportJob.Status.FINALIZING
    limit = retry.MAX_FINALIZATION_ATTEMPTS
    for at in _around(case):
        freeze(patch, at)
        for attempts, wanted in ((limit - 1, True), (limit, False)):
            job = NS(pk=1, status=status, finalization_attempts=attempts, updated_at=None)
            patch.setattr(retry.TenantImportJob, "objects", Rows([job]))

            def pick(result, job=job):
                return result, job.updated_at

            yield (1,), {}, (wanted, at if wanted else None), pick


def closed_text(case, patch):
    """A backup pause counts from its drain deadline, or from now when none is set."""
    from apps.backup import pause_answer
    from apps.tenant_migration import gate_runtime
    seen = []
    patch.setattr(pause_answer, "minutes_left", lambda until: seen.append(until) or 1)
    backup = gate_runtime.SourceMigrationGate.Purpose.BACKUP
    end = case.bounds[1]
    for at in _around(case):
        freeze(patch, at)
        for until, wanted in ((None, at), (end, end)):
            def pick(result):
                return "1 minute" in result, _drain(seen)(result)

            yield (NS(purpose=backup, presign_drain_until=until),), {}, (True, [wanted]), pick


def dead_import_run(case, patch):
    from apps.tenant_migration import import_rollback as module
    seen = []
    patch.setattr(module, "import_run_lock", lambda pk: nullcontext(NS(acquired=True)))
    patch.setattr(module.TenantImportJob, "objects", Rows([NS(pk=1)]))
    patch.setattr(module, "_is_dead", lambda job, now: not seen.append(now))
    patch.setattr(module, "rollback_import_objects", lambda job: None)
    for at in _around(case):
        freeze(patch, at)

        def pick(result):
            return result, _drain(seen)(result)

        yield (1,), {}, (True, [at]), pick
        yield (1,), {"now": case.bounds[0]}, (True, [case.bounds[0]]), pick


def offline_abort(case, patch):
    """The first instant an import was stopped is kept."""
    from apps.tenant_migration import offline_stop as module
    no_transactions(patch)
    patch.setattr(module, "lock_archive", lambda digest: None)
    space = NS(pk=3, lifecycle_state="importing")
    patch.setattr(module, "lock_makerspace", lambda *a, **k: space)
    patch.setattr(module, "_require_stoppable", lambda job: None)
    patch.setattr(module, "_abort_signed", lambda job: False)
    patch.setattr(module.target_state, "transition_target", lambda *a: 1)
    patch.setattr(module.audit, "record", lambda *a, **k: None)
    earlier = case.bounds[0]
    for at in _around(case):
        freeze(patch, at)
        for had, wanted in ((None, at), (earlier, earlier)):
            locked = NS(pk=1, terminal_at=had, source_archive_digest="d", save=lambda **k: None)
            patch.setattr(module.TenantImportJob, "objects", Rows([locked]))
            job = NS(pk=1, source_archive_digest="d", target_makerspace_id=3)

            def pick(_result, locked=locked):
                return locked.terminal_at

            yield ("actor", job, "none"), {}, wanted, pick


def move_artifacts(case, patch):
    """A finished move's file is deleted from the instant it is as old as the retention."""
    from django.conf import settings
    from apps.tenant_migration import selfhost_move as module
    patch.setattr(module, "transaction", ATOMIC)
    patch.setattr(module, "lock_makerspace_rows", lambda ids, role: Rows([1]))
    removed = []
    patch.setattr(module, "_delete_artifact", lambda move, actor, **_more: removed.append(move.pk) or 1)
    patch.setattr(settings, "SELFHOST_MOVE_ARTIFACT_RETENTION_DAYS", 3, raising=False)
    end = case.bounds[1]
    old = timedelta(days=3)

    def move(pk, updated, status=module.Status.EXPORTED, path="p"):
        return NS(pk=pk, makerspace_id=pk, status=status, updated_at=updated, artifact_path=path)

    patch.setattr(module.SelfHostMoveRequest, "objects", Rows([
        move(1, end - old - EDGE), move(2, end - old), move(3, end - old + EDGE),
        move(4, end - old - DAY, path=""), move(5, end - old - DAY, status=module.Status.EXPORTING)]))

    def pick(result):
        return result, _drain(removed)(result)

    freeze(patch, end)
    yield (), {}, (2, [1, 2]), pick
    yield (), {"now": end + EDGE}, (3, [1, 2, 3]), pick


def silent_move(case, patch):
    """Silent for five minutes once started; still queued for a whole lease."""
    from apps.tenant_migration import selfhost_move_heartbeat as module
    now, lease = case.bounds[1], 900
    silent, queued = timedelta(seconds=module.SILENT_SECONDS), timedelta(seconds=lease)
    status = module.SelfHostMoveRequest.Status.EXPORTING

    def row(pk, heartbeat, updated):
        return NS(pk=pk, status=status, heartbeat_at=heartbeat, updated_at=updated)

    started = now - DAY
    rows = Rows([
        row(1, now - silent - EDGE, started), row(2, now - silent, started), row(3, now - silent + EDGE, started),
        row(4, None, now - queued - EDGE), row(5, None, now - queued), row(6, None, now - queued + EDGE),
        row(7, now - DAY, now - queued)])
    assert module.SILENT_SECONDS == 300
    yield (now, lease), {}, [1, 2, 4, 5, 7], lambda q: [r.pk for r in rows.filter(q)]


def recovery_instant(case, patch):
    from django.conf import settings
    from apps.tenant_migration import selfhost_move_notifications, selfhost_move_recovery as module
    seen = []
    patch.setattr(module, "interrupted", lambda now, lease: seen.append((now, lease)) or Q(pk=-1))
    patch.setattr(module.SelfHostMoveRequest, "objects", Rows([]))
    patch.setattr(selfhost_move_notifications, "notify_status", lambda move: None)
    lease = settings.TENANT_MIGRATION_GATE_LEASE_SECONDS
    for at in _around(case):
        freeze(patch, at)

        def pick(result):
            return result, _drain(seen)(result)

        yield (), {}, (0, [(at, lease)]), pick


def renewed_lease(case, patch):
    from django.conf import settings
    from apps.tenant_migration import source_gate_quiesce as module
    patch.setattr(module, "transaction", ATOMIC)
    lease = NS(makerspace_id=123, owner_id="o", fencing_token=4)
    for at in _around(case):
        freeze(patch, at)
        gate = NS(owner_id="o", fencing_token=4, state=module.SourceMigrationGate.State.QUIESCED,
                  heartbeat_at=None, lease_expires_at=case.bounds[0], save=lambda **k: None)
        patch.setattr(module, "_gate_for_update", lambda space, gate=gate: Rows([gate]))

        def pick(_result, gate=gate):
            return gate.heartbeat_at, gate.lease_expires_at

        yield (lease,), {}, (at, at + timedelta(seconds=settings.TENANT_MIGRATION_GATE_LEASE_SECONDS)), pick


def pause_in_use(case, patch):
    """A lease has run out from its own instant; an export runs only before its deadline."""
    from apps.tenant_migration import source_gate_reopen as module
    now = case.bounds[1]
    patch.setattr(module.MakerspaceRestoreOperation, "objects", Rows([]))
    patch.setattr(module.SelfHostMoveRequest, "objects", Rows([]))
    patch.setattr(module.TenantDumpCapture, "objects", Rows([]))
    patch.setattr(module.DataExportJob, "objects", Rows([]))
    for expires, wanted in ((now - EDGE, ""), (now, ""), (now + EDGE, "held"), (None, "")):
        gate = NS(pk=123, owner_id="o", state="quiesced", lease_expires_at=expires)
        yield (gate, now), {}, wanted, None
    export = NS(pk="o", makerspace_id=123, status=next(iter(module.RUNNING_EXPORT)))
    gate = NS(pk=123, owner_id="o", state="quiesced", lease_expires_at=now + DAY)
    for deadline, wanted in ((now - EDGE, ""), (now, ""), (now + EDGE, "running")):
        patch.setattr(module.DataExportJob, "objects", Rows([export]))
        patch.setattr(module.storage, "job_deadline", lambda job, deadline=deadline: deadline)
        yield (gate, now), {}, wanted, None


def ending_pause(case, patch):
    from apps.tenant_migration import source_gate_reopen as module
    no_transactions(patch)
    seen = []
    gate = NS(state="quiesced", fencing_token=2, lease_expires_at=case.bounds[0])
    patch.setattr(module, "try_acquire_exclusive", lambda pk: True)
    patch.setattr(module, "_gate_for_update", lambda pk: Rows([gate]))
    patch.setattr(module, "_in_use", lambda gate, now: seen.append(now) or "")
    patch.setattr(module, "_open", lambda gate, actor, action: "opened")
    for at in _around(case):
        freeze(patch, at)

        def pick(result):
            return result, _drain(seen)(result)

        yield (NS(pk=123), "actor"), {"fencing_token": 2}, ("opened", [at]), pick
        yield (NS(pk=123), "actor"), {"fencing_token": 2, "now": case.bounds[0]}, ("opened", [case.bounds[0]]), pick


def shown_pause(case, patch):
    from apps.tenant_migration import source_gate_reopen as module
    seen = []
    gate = NS(makerspace="s", state="quiesced", fencing_token=2, lease_expires_at=case.bounds[0])
    patch.setattr(module.SourceMigrationGate, "objects", Rows([gate]))
    patch.setattr(module, "_in_use", lambda gate, now: seen.append(now) or "")
    for at in _around(case):
        freeze(patch, at)

        def pick(result):
            return result["can_reopen"], _drain(seen)(result)

        yield ("s",), {}, (True, [at]), pick
        yield ("s",), {"now": case.bounds[0]}, (True, [case.bounds[0]]), pick


def ended_run(case, patch):
    """An export is dead from its deadline; a capture only once its lease is no longer ahead."""
    from apps.tenant_migration import source_gate_sweep as module
    now = case.bounds[1]
    running = module.DataExportJob.Status.RUNNING
    patch.setattr(module.TenantDumpCapture, "objects", Rows([]))
    patch.setattr(module.SelfHostMoveRequest, "objects", Rows([]))
    job = NS(pk="o", makerspace_id=123, status=running)
    gate = NS(pk=123, owner_id="o", lease_expires_at=now)
    for deadline, ended in ((now - EDGE, True), (now, True), (now + EDGE, False)):
        patch.setattr(module.DataExportJob, "objects", Rows([job]))
        patch.setattr(module.storage, "job_deadline", lambda job, deadline=deadline: deadline)
        yield (gate, now), {}, ended, callable
    patch.setattr(module.DataExportJob, "objects", Rows([]))
    capture = NS(pk="o", makerspace_id=123, status="other")
    patch.setattr(module.TenantDumpCapture, "objects", Rows([capture]))
    for expires, ended in ((now - EDGE, True), (now, True), (now + EDGE, False)):
        yield (NS(pk=123, owner_id="o", lease_expires_at=expires), now), {}, ended, callable


def freeze_sweep(case, patch):
    from apps.tenant_migration import source_gate_sweep as module
    seen = []
    state = module.State.QUIESCED
    patch.setattr(module, "transaction", ATOMIC)
    patch.setattr(module.SourceMigrationGate, "objects", Rows([NS(pk=123, state=state, owner_id="o")]))
    patch.setattr(module, "try_acquire_exclusive", lambda pk: True)
    patch.setattr(module, "_record_of_ended_run", lambda gate, now: seen.append(now))
    for at in _around(case):
        freeze(patch, at)

        def pick(result):
            return result, _drain(seen)(result)

        yield (), {}, (0, [at]), pick
        yield (), {"now": case.bounds[0]}, (0, [case.bounds[0]]), pick


def target_abort(case, patch):
    from apps.tenant_migration import target_abort as module
    seen = []
    no_transactions(patch)
    patch.setattr(module, "lock_archive", lambda digest: None)
    patch.setattr(module, "_require_never_live", lambda pairing, job: None)
    patch.setattr(module, "extend_import_retention", lambda job: None)
    patch.setattr(module, "give_up", lambda job, now: seen.append(now))
    receipt = NS(migration_id=1, receipt_id=2, signer_fingerprint="f", source_deployment_id="s",
                 target_deployment_id="t", format_version=1)
    patch.setattr(module, "issue_local_receipt", lambda pairing, operation: receipt)
    patch.setattr(module, "persisted_envelope", lambda receipt: "envelope")
    patch.setattr(module.audit, "record", lambda *a, **k: None)
    pairing = NS(pk=1, archive_digest="d", migration_id=9)
    patch.setattr(module.MigrationPairing, "objects", Rows([pairing]))
    patch.setattr(module.MigrationReceipt, "objects", Rows([]))
    earlier = case.bounds[0]
    for at in _around(case):
        freeze(patch, at)
        for had, wanted in ((None, at), (earlier, earlier)):
            job = NS(pk=9, terminal_at=had, save=lambda **k: None)
            patch.setattr(module.TenantImportJob, "objects", Rows([job]))

            def pick(result, job=job):
                return result, job.terminal_at, _drain(seen)(result)

            yield (), {"pairing": pairing, "actor": "a"}, ("envelope", wanted, [at]), pick


def migration_sweep(case, patch):
    """No clock of its own: it runs every sweep, and one failing sweep does not stop the next."""
    from apps.tenant_migration import (selfhost_move, selfhost_move_recovery, source_gate_sweep,
                                       tasks, tenant_dump_database_cleanup, tenant_dump_staging)

    from apps.tenant_migration import task_gate
    # The task boundary (recovery mode, tenant gate) is its own operation; the body is what is judged here.
    patch.setattr(task_gate.TenantGateTask, "__call__", lambda self, *a, **k: self.run(*a, **k))

    def boom():
        raise RuntimeError("one sweep")

    patch.setattr(tenant_dump_staging, "sweep_stale_staging", lambda: 1)
    patch.setattr(tenant_dump_database_cleanup, "sweep_stale_databases", boom)
    patch.setattr(selfhost_move_recovery, "fail_interrupted_selfhost_move_exports", lambda: 2)
    patch.setattr(source_gate_sweep, "release_interrupted_freezes", lambda: 4)
    patch.setattr(selfhost_move, "sweep_selfhost_move_artifacts", lambda: 8)
    patch.setattr(tasks, "note_failure", lambda *a: None)
    yield (), {}, 15, None


CASES = register((
    ("space_controls.announcements", "_claim_sends", announcement_send),
    ("space_controls.held_mail", "cancel_held_mail", held_mail),
    ("space_controls.held_mail", "close_unknown_mail", unknown_mail),
    ("space_controls.held_notices", "cancel_held_notices", held_notices),
    ("space_controls.schedule_mail", "reminder_filter", reminder_window),
    ("tenant_migration.finalization_retry", "_count_attempt", finalization_count),
    ("tenant_migration.gate_runtime", "_closed_text", closed_text),
    ("tenant_migration.import_rollback", "rollback_dead_import", dead_import_run),
    ("tenant_migration.offline_stop", "_abort", offline_abort),
    ("tenant_migration.selfhost_move", "sweep_selfhost_move_artifacts", move_artifacts),
    ("tenant_migration.selfhost_move_heartbeat", "interrupted", silent_move),
    ("tenant_migration.selfhost_move_recovery", "fail_interrupted_selfhost_move_exports", recovery_instant),
    ("tenant_migration.source_gate_quiesce", "renew_closed", renewed_lease),
    ("tenant_migration.source_gate_reopen", "_in_use", pause_in_use),
    ("tenant_migration.source_gate_reopen", "end_pause", ending_pause),
    ("tenant_migration.source_gate_reopen", "pause_status", shown_pause),
    ("tenant_migration.source_gate_sweep", "_record_of_ended_run", ended_run),
    ("tenant_migration.source_gate_sweep", "release_interrupted_freezes", freeze_sweep),
    ("tenant_migration.target_abort", "abort_unfinished_import", target_abort),
    ("tenant_migration.tasks", "sweep_tenant_migration_artifacts_task", migration_sweep),
))
