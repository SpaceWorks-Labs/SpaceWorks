"""D04: expired report files of a frozen or moved space: which are chosen, and the second look under the locks."""
from contextlib import nullcontext
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, no_db, nothing, row, table

EARLIER, LATER = timedelta(days=-1), timedelta(days=1)
DUE = (True, True, False)  # a limit one microsecond behind, exactly now, one ahead
AHEAD = (False, False, True)  # something that lasts only while its limit is still ahead
_EXPORT, _FILE = "operations.report_export_closed", "operations.report_file_closed"


def _gates(patch, *gates):
    from apps.tenant_migration.models_source_gate import SourceMigrationGate
    table(patch, SourceMigrationGate, *gates)


def _gate(space, state="migrated_out", lease=None):
    return row(space, makerspace_id=space, state=state, lease_expires_at=lease)


def _world(module, case, patch):
    """Locks, tenant scope, storage and audit answer nothing; the storage and audit calls are kept."""
    from django.utils import timezone
    no_db(patch)
    patch.setattr(timezone, "now", lambda: case.now)
    gone, audited = [], []
    patch.setattr(module, "tenant_context", lambda *a, **k: nullcontext())
    patch.setattr(module, "lock_makerspace", lambda pk, **k: NS(pk=pk))
    patch.setattr(module, "delete_report_object", lambda key: gone.append(key) or True)
    patch.setattr(module, "record", lambda *a, **k: audited.append(a[1]))
    return gone, audited


def expired_jobs(invoke, case, patch):
    from apps.operations.models_report_exports import ReportExportJob
    now = case.now

    def job(pk, expires, state="migrated_out", lease=None):
        gate = NS(state=state, lease_expires_at=lease)
        return row(pk, makerspace=NS(source_migration_gate=gate), expires_at=expires)

    for step, due in zip(STEPS, DUE):
        table(patch, ReportExportJob, job(1, now + step), job(2, now + EARLIER, "quiesced", now + step),
              job(3, now + EARLIER, "open"))
        assert [j.pk for j in invoke(now)] == ([1, 2] if due else []), (case.name, step)


def still(invoke, case, patch):
    from django.utils import timezone
    patch.setattr(timezone, "now", lambda: case.now)
    for step, ahead in zip(STEPS, AHEAD):
        _gates(patch, _gate(2, "quiesced", case.now + step))
        assert invoke(2) is not ahead, (case.name, step)  # a freeze that is still renewed waits


def retire_export(invoke, case, patch):
    from apps.operations import report_export_closed as module
    from apps.operations.models_report_exports import ReportExportJob
    from apps.operations.models_report_schedules import ReportFileCleanup
    gone, _ = _world(module, case, patch)
    _gates(patch, _gate(2))
    table(patch, ReportFileCleanup)
    for step, due in zip(STEPS, DUE):
        gone.clear()
        space = NS(pk=2)
        patch.setattr(module, "lock_makerspace", lambda pk, **k: space)
        table(patch, ReportExportJob, row(1, makerspace=space, expires_at=case.now + step, object_key="k", delete=nothing))
        invoke(NS(pk=1, makerspace_id=2))
        assert gone == (["k"] if due else []), (case.name, step)


def chosen_spaces(invoke, case, patch):
    for step, ahead in zip(STEPS, AHEAD):
        _gates(patch, _gate(1, "quiesced", case.now + step), _gate(2, "draining"), _gate(3, "open"))
        assert list(invoke(case.now)) == ([2] if ahead else [1, 2]), (case.name, step)


def sweep(invoke, case, patch):
    from apps.operations import report_file_closed as module
    from apps.operations.models_report_exports import ReportExportJob
    from apps.operations.models_report_schedules import ReportDelivery, ReportFileCleanup
    now, waiting = case.now, ReportDelivery.Status.WAITING
    taken = []
    patch.setattr(module, "retire_closed_file", lambda space, key: taken.append(key))
    patch.setattr(module, "rotation", NS(turn=lambda rows, *a: rows))
    patch.setattr(module, "bounded", NS(page=lambda rows, *a: rows))
    patch.setattr(module, "keep_going", lambda *a, **k: nullcontext())
    _gates(patch, _gate(2))

    def delivery(pk, expires, status="sent", created=now + EARLIER):
        return row(pk, schedule=NS(makerspace_id=2), expires_at=expires, status=status, created_at=created,
                   object_key=f"d{pk}")

    for step, due, ahead in zip(STEPS, DUE, AHEAD):
        table(patch, ReportExportJob)
        table(patch, ReportFileCleanup, row(1, next_attempt_at=now + step, source_makerspace_id=2, object_key="r"))
        table(patch, ReportDelivery, delivery(1, now + step),
              delivery(2, now + EARLIER, waiting, now - module.WAIT_LIMIT + step))
        taken.clear()
        invoke(now)
        expected = (["r", "d1"] if due else []) + ([] if ahead else ["d2"])
        assert taken == expected, (case.name, step)


def retire_file(invoke, case, patch):
    from apps.operations import report_file_closed as module
    from apps.operations.models_report_schedules import ReportDelivery, ReportFileCleanup
    now, waiting = case.now, ReportDelivery.Status.WAITING
    gone, _ = _world(module, case, patch)
    patch.setattr(module, "still_closed", lambda space: True)

    def run(retry, expires, status="sent", created=now + EARLIER):
        gone.clear()
        table(patch, ReportDelivery, row(1, schedule=NS(makerspace=NS(pk=2)), object_key="k", expires_at=expires,
                                         status=status, created_at=created))
        table(patch, ReportFileCleanup, row(1, object_key="k", next_attempt_at=retry, delete=nothing))
        patch.setattr(module, "lock_makerspace", lambda pk, **k: ReportDelivery.objects.rows[0].schedule.makerspace)
        invoke(2, "k")
        return gone == ["k"]

    for step, due, ahead in zip(STEPS, DUE, AHEAD):
        assert run(now + step, now + EARLIER) is due, (case.name, "retry", step)
        assert run(now, now + step) is due, (case.name, "link", step)
        assert run(now, now + EARLIER, waiting, now - module.WAIT_LIMIT + step) is not ahead, (case.name, "mail", step)


CASES = dict(case_of(module, name, exercise) for module, name, exercise in (
    (_EXPORT, "closed_expired_jobs", expired_jobs), (_EXPORT, "still_closed", still),
    (_EXPORT, "retire_closed_export", retire_export), (_FILE, "_closed_spaces", chosen_spaces),
    (_FILE, "sweep_closed_report_files", sweep), (_FILE, "retire_closed_file", retire_file)))
