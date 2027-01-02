"""Round 15 lane A shard 06 (decisions 760, 898): the personal-export job world - ``DataExportJob`` rows of fidelity SUBJECT.

A personal export is only started while it has not expired (``expires_at > now``, strict) and a worker that overran its deadline is failed once ``deadline_at < now`` (strict). The oracle is the job's own
status: a job that left its initial state was reached by the real function. The archive build is never reached for a member without a membership (the claim ends in the failure path), so no object storage is touched.

* ``subject_services.run_subject_export``  a PENDING job is claimed only while ``expires_at > now``; its Celery wrapper is credited through it
* ``subject_tasks.sweep_subject_exports_task``  the recovery sweep starts a PENDING job only while ``expires_at > now`` and fails a RUNNING job only when ``deadline_at < now``; its Beat entry is credited through it
"""
from datetime import timedelta
from uuid import uuid4

from tests.census.round11_r5_world_census_D04 import liveness, make
from tests.census.round11_r8_world_census_D04 import ZERO, new_user
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)
_JOB = "apps.data_export.models.DataExportJob"


def _pending(tenant, value):
    row = make(_JOB, "expires_at", fidelity="SUBJECT", status="pending", requested_by=lambda t, v: new_user("r15a"),
               object_key=lambda t, v: "data-exports/census/" + uuid4().hex + ".zip")(tenant, value)
    row.initial = "pending"
    return row


def _running(tenant, value):
    row = make(_JOB, "deadline_at", fidelity="SUBJECT", status="running", requested_by=lambda t, v: new_user("r15a"),
               expires_at=lambda t, v: v + DAY, object_key=lambda t, v: "data-exports/census/" + uuid4().hex + ".zip")(tenant, value)
    row.initial = "running"
    return row


def _moved(by_id):
    def call(invoke, tenant, at, row):
        from apps.data_export.models import DataExportJob
        invoke(row.pk) if by_id else invoke()
        return {row.pk} if DataExportJob.objects.get(pk=row.pk).status != row.initial else set()
    return call


_S, _T = "data_export.subject_services", "data_export.subject_tasks"
CASES = {
    key(_S, "run_subject_export"): liveness(key(_S, "run_subject_export"), ((_pending, "live_gt", ZERO),), _moved(True), scoped=False, per_probe=True),
    key(_T, "sweep_subject_exports_task"): liveness(key(_T, "sweep_subject_exports_task"),
                                                    ((_pending, "live_gt", ZERO), (_running, "due_lt", ZERO)), _moved(False), scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
