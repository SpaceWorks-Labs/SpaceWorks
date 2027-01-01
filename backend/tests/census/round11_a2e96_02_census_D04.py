"""D04: the expired and dead export rows of paused, moved and archived spaces, around each time limit."""
from datetime import timedelta
from types import SimpleNamespace as NS

from tests.census.round11_r40a_00_census_D04 import STEPS, case_of, row, table

LATER, EARLIER = timedelta(days=1), timedelta(days=-1)
DUE = (True, True, False)  # a limit one microsecond behind, exactly now, one ahead


def _job(pk, now, *, status="available", state=None, lease=None, owner=None, archived=False, expires=None,
         fidelity="REDACTED", deadline=None, started=None, created=None):
    gate = None if state is None else NS(state=state, lease_expires_at=lease, owner_id=owner)
    space = NS(archived_at=now + EARLIER if archived else None, source_migration_gate=gate)
    return row(pk, status=status, makerspace=space, expires_at=expires or now + EARLIER, fidelity=fidelity,
               deadline_at=deadline, started_at=started, created_at=created or now + EARLIER)


def _found(patch, jobs, call):
    from apps.data_export.models import DataExportJob
    table(patch, DataExportJob, *jobs)
    return {job.pk for job in call()}


def archived(invoke, case, patch):
    now = case.now
    for step, due in zip(STEPS, DUE):
        jobs = [_job(1, now, archived=True, expires=now + step),
                _job(2, now, archived=True, state="open", expires=now + step),
                _job(3, now), _job(4, now, archived=True, state="quiesced"),
                _job(5, now, archived=True, status="running")]
        assert _found(patch, jobs, lambda: invoke(now)) == ({1, 2} if due else set()), (case.name, step)


def overdue(invoke, case, patch):
    from apps.data_export.models import DataExportJob
    now = case.now
    stale = now - timedelta(hours=1)
    run = dict(status="running")
    for step, due in zip(STEPS, DUE):
        jobs = [_job(1, now, deadline=now + step, **run),
                _job(2, now, started=stale + step, **run),
                _job(3, now, created=stale + step, **run),
                _job(4, now, deadline=now + LATER, started=stale + EARLIER, **run),
                _job(5, now, deadline=now + step, status="available")]
        found = _found(patch, jobs, lambda: invoke(DataExportJob.objects.all(), now, stale))
        assert found == ({1, 2, 3} if due else set()), (case.name, step)
        # A member's own export is ended only once its file has expired as well.
        subject = [_job(6, now, deadline=now + EARLIER, expires=now + step, fidelity="SUBJECT", **run)]
        found = _found(patch, subject, lambda: invoke(DataExportJob.objects.all(), now, stale))
        assert found == ({6} if due else set()), (case.name, step)


def closed_running(invoke, case, patch):
    now = case.now
    stale = now - timedelta(hours=1)
    dead = dict(status="running", deadline=now + EARLIER)
    for step, due in zip(STEPS, DUE):
        jobs = [_job(1, now, state="draining", expires=now + step, **dead),
                _job(2, now, state="quiesced", lease=now + step, **dead),
                _job(3, now, state="draining", owner=3, **dead),
                _job(4, now, state="migrated_out", expires=now + LATER, **dead),
                _job(5, now, archived=True, expires=now + LATER, **dead),
                _job(6, now, **dead),
                _job(7, now, state="migrated_out", status="running", deadline=now + step, expires=now + LATER)]
        expected = {4, 5} | ({1, 2, 7} if due else set())
        assert _found(patch, jobs, lambda: invoke(now, stale)) == expected, (case.name, step)


CASES = dict(case_of("data_export.tasks", name, exercise) for name, exercise in (
    ("archived_expired_jobs", archived), ("overdue_running", overdue), ("closed_stale_running_jobs", closed_running)))
