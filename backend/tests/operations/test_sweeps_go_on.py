"""One space or row that fails never ends a periodic job for the others (no database)."""
from unittest.mock import create_autospec
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace as Row

import pytest
from celery.exceptions import SoftTimeLimitExceeded
from rest_framework.exceptions import NotFound

from apps.operations.cloud_jobs import bounded
from apps.operations.cloud_jobs.contracts import BudgetExpired, GuardLost
from apps.operations.sweep_isolation import keep_going


def test_a_failure_is_logged_without_its_text_and_the_loop_goes_on(caplog):
    done = []
    for number in (1, 2):
        with keep_going("example", row_id=number):
            if number == 1:
                raise NotFound("private detail")
            done.append(number)
    assert done == [2]
    record, = caplog.records
    assert (record.levelname, record.job, record.row_id, record.error_type) == ("ERROR", "example", 1, "NotFound")
    assert "private detail" not in caplog.text


@pytest.mark.parametrize("stop", [SoftTimeLimitExceeded, BudgetExpired, GuardLost, KeyboardInterrupt])
def test_a_run_that_must_stop_still_stops(stop):
    with pytest.raises(stop):
        with keep_going("example"):
            raise stop()


def test_a_replaced_storage_attempt_still_stops():
    from apps.storage_capabilities.contracts import CapabilityError
    with pytest.raises(CapabilityError):
        with keep_going("example"):
            raise CapabilityError("storage_attempt_fenced")


class Rows:
    """A queryset that answers `rows` whatever is asked."""

    def __init__(self, *rows):
        self.rows = rows

    def __iter__(self):
        return iter(self.rows)

    def __getattr__(self, name):
        return lambda *args, **kwargs: self


@pytest.fixture
def worked(monkeypatch):
    """Every write is admitted; `step` fails for the first row or space and notes the others."""
    seen = []

    @contextmanager
    def admit(*args, **kwargs):
        yield True

    def step(row, *args, **kwargs):
        key = getattr(row, "pk", row)
        seen.append(key)
        if key == 1:
            raise NotFound()
        return 1

    monkeypatch.setattr("apps.tenant_migration.gate_runtime.fanout_tenant_write", admit)
    return Row(seen=seen, admit=admit, step=step, patch=monkeypatch.setattr)


def test_report_files_and_exports(worked, monkeypatch):
    from apps.operations import report_delivery_retention as files, report_export_jobs as exports
    lists = {
        "report-expired-files": [Row(pk=pk, schedule=Row(makerspace_id=pk)) for pk in (1, 2)],
        "report-file-cleanup": [Row(pk=1), Row(pk=3)],
        "queued-report-exports": [Row(pk=1), Row(pk=4)], "expired-report-exports": [], "closed-report-exports": [],
    }
    worked.patch(bounded, "page", lambda rows, label, **kwargs: lists[label])
    worked.patch(files, "fanout_tenant_write", worked.admit)
    worked.patch(files, "_queue_expired_file", worked.step)
    worked.patch(files, "_delete_one", worked.step)
    worked.patch(exports, "run_export_job", worked.step)
    worked.patch(exports.rotation, "turn", lambda rows, _label, limit: rows)
    from django.utils import timezone
    files.sweep_report_files(timezone.now())
    exports.sweep_export_jobs(timezone.now())
    assert worked.seen == [1, 2, 1, 3, 1, 4]


def test_expired_exports(worked, monkeypatch):
    from django.utils import timezone
    from apps.operations import report_export_jobs as exports
    from apps.tenant_migration.gate_errors import SourceMigrationGateClosed
    due = [Row(pk=pk, makerspace_id=pk) for pk in (1, 2, 3)]
    worked.patch(bounded, "page", lambda rows, label, **kwargs: due if label == "expired-report-exports" else [])

    @contextmanager
    def write(space_id, operation):
        worked.seen.append(space_id)
        if space_id == 2:
            raise SourceMigrationGateClosed("closed")
        yield

    worked.patch(exports, "report_file_write", write)
    worked.patch(exports.rotation, "turn", lambda rows, _label, limit: rows)
    worked.patch(exports, "lock_makerspace_rows", create_autospec(exports.lock_makerspace_rows, side_effect=lambda *args, **kwargs: (_ for _ in ()).throw(NotFound())))
    exports.sweep_export_jobs(timezone.now())
    assert worked.seen == [1, 2, 3]


def test_follow_ups_and_contributor_upkeep(worked):
    from apps.events import join_followup, tasks_contributions
    spaces = Rows(Row(pk=1), Row(pk=2))
    worked.patch("apps.makerspaces.servability.servable_queryset", lambda *args, **kwargs: spaces)
    worked.patch(join_followup, "_funnel_live", lambda space: True)
    worked.patch(join_followup, "_send_for_space", worked.step)
    assert join_followup.send_join_followups() == 1
    worked.patch("apps.makerspaces.scheduled_scope.live_space_ids", lambda *args: {1, 2})
    worked.patch(tasks_contributions, "servable_queryset", lambda *args, **kwargs: spaces)
    worked.patch(tasks_contributions, "runtime_active", lambda label: True)
    worked.patch(tasks_contributions, "fanout_tenant_write", worked.admit)
    worked.patch(tasks_contributions, "maintain_tenant", worked.step)
    tasks_contributions.sweep_contributor_maintenance_task.run()
    assert worked.seen == [1, 2, 1, 2]


def test_report_reading_of_hosting_invoices(worked):
    from datetime import UTC, datetime, timedelta
    from apps.managed_hosting import billing_notices
    now = datetime(2027, 1, 20, 12, tzinfo=UTC)
    rows = [Row(pk=pk, makerspace_id=pk, makerspace=Row(timezone="UTC"), due_on=now.date() - timedelta(days=2),
                created_at=now - timedelta(days=30)) for pk in (1, 2)]
    worked.patch(bounded, "page", lambda *args, **kwargs: rows)
    worked.patch(billing_notices, "plans_enabled", lambda: True)
    worked.patch(billing_notices, "hosting_active", lambda: True)
    worked.patch(billing_notices, "notify", worked.step)
    assert billing_notices.sweep(now) == 1
    assert worked.seen == [1, 2]


def test_an_import_whose_files_stay_keeps_its_row_and_the_others_go_on(worked, monkeypatch):
    from apps.tenant_migration import import_job_cleanup as cleanup
    seen = []
    monkeypatch.setattr(cleanup, "_claim_named_cleanup_lease", lambda *args, **_more: True)
    monkeypatch.setattr(cleanup, "transaction", Row(atomic=nullcontext))
    monkeypatch.setattr(bounded, "page", lambda *args, **kwargs: [Row(pk=1), Row(pk=2)])  # not 3

    class Jobs(Rows):
        def values(self, *args):
            return [{"pk": pk, "target_makerspace_id": None, "archive_path": ""} for pk in (1, 2, 3)]

        def select_for_update(self):
            return self

        def filter(self, *args, **kwargs):
            if "pk__in" in kwargs:
                seen.append(sorted(kwargs["pk__in"]))
            return self

        def values_list(self, *args, **kwargs):
            return [1, 2, 3] if len(seen) == 1 else []

        def __getitem__(self, item):
            return self

    monkeypatch.setattr(cleanup.TenantImportJob, "objects", Jobs())
    monkeypatch.setattr(cleanup.PeriodicTaskRun, "objects", Rows())
    monkeypatch.setattr("apps.tenant_migration.object_import.rollback_import_objects", worked.step)
    cleanup.cleanup_expired_import_jobs()
    assert worked.seen == [1, 2]
    # Only the job whose files are gone is locked for deletion: 1 failed, 3 was not reached in this run.
    assert seen[0] == [1, 2, 3] and seen[1] == [2]


def test_expired_exports_and_backups(worked):
    from apps.backup import services_access as backups
    from apps.data_export import tasks as exports
    from apps.operations.cloud_jobs import rotation
    lists = {"overdue-export-recovery": [], "expired-export-purge": [Row(pk=1, makerspace_id=1), Row(pk=2, makerspace_id=2)],
             "frozen-export-purge": [Row(pk=1), Row(pk=3)], "expired-archives": [Row(pk=1), Row(pk=4)]}
    worked.patch(bounded, "page", lambda rows, label, **kwargs: lists[label])
    worked.patch(rotation, "turn", lambda *args: None)
    worked.patch("apps.accounts.rbac.scope_for_scheduled_work", lambda rows, **kwargs: rows)
    worked.patch(exports, "frozen_expired_jobs", lambda now: exports.DataExportJob.objects.none())  # joined by OR
    worked.patch(exports, "fanout_tenant_write", worked.admit)
    worked.patch(exports, "_purge_expired_job", worked.step)
    worked.patch(exports, "_purge_frozen_job", worked.step)
    worked.patch(backups, "_may_go", lambda archive, checked: True)
    worked.patch(backups, "_purge_archive", worked.step)
    assert exports.purge_expired_exports_task.run()["deleted"] == 2
    assert backups.purge_expired_archives() == 1
    assert worked.seen == [1, 2, 1, 3, 1, 4]


def test_a_move_notice_that_fails_leaves_the_other_notices_going(worked):
    from unittest.mock import MagicMock

    from apps.tenant_migration import selfhost_move_recovery as recovery
    moves = [MagicMock(pk=pk) for pk in (1, 2)]

    class Stuck(Rows):
        def values_list(self, *args, **kwargs):
            return Row(iterator=lambda **options: [(1, 1), (2, 2)])

        def first(self):
            return moves[len(marked)]
    marked = []
    worked.patch(recovery, "SelfHostMoveRequest", Row(objects=Stuck()))
    worked.patch(recovery, "interrupted", lambda *args: None)
    worked.patch(recovery, "transaction", Row(atomic=nullcontext, on_commit=lambda run: None))
    worked.patch(recovery, "try_acquire_exclusive", lambda space_id: True)
    worked.patch(recovery, "lock_makerspace_rows", create_autospec(recovery.lock_makerspace_rows, side_effect=lambda *args, **kwargs: Row(first=lambda: object())))
    worked.patch(recovery, "export_output_path", lambda *args: None)
    worked.patch(recovery.audit, "record", lambda *args, **kwargs: None)
    worked.patch(recovery, "release_run_of", lambda space_id, attempt: marked.append(space_id))
    worked.patch("apps.tenant_migration.selfhost_move_notifications.notify_status", worked.step)
    assert recovery.fail_interrupted_selfhost_move_exports() == 2
    assert worked.seen == [1, 2]
