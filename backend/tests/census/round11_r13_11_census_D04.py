"""Round 13 shard 11 (decisions 832, 898): the machine job-flow clock - quote expiry / reminder and pickup reminders on ELAPSED days.

Same probe clocks and tenant-per-check discipline as shard 01 (a fresh tenant with the job-requests capability on); the three actions (``decline_quote``, ``_remind_quote``,
``_remind_pickup``) are recorders, so the oracle is which job reaches which action. Every window is ``timedelta(days=N)`` (decision 898), never a calendar span:

* a quoted job (not yet approved) is declined as expired once ``quote_expires_at <= now`` (inclusive)
* it is reminded once ``quoted_at <= now - QUOTE_REMINDER_DAY d`` (inclusive) while ``quote_expires_at > now`` and no reminder was sent
* a completed job gets pickup reminder 1 once ``completed_at <= now - 3 d`` and reminder 2 (after one was sent) once ``completed_at <= now - 10 d`` (both inclusive)
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import ZERO
from tests.census.scenarios_census_D04 import key

DAY = timedelta(days=1)


def _job(field, **fixed):
    def build(tenant, value):
        from apps.machines import job_policy
        from apps.machines.models import MachineServiceRequest as Job, MachineType
        from apps.machines.models_service_requests import ServiceQueue
        space = tenant.space
        space.enabled_modules = sorted(set(space.enabled_modules) | {"machine_service"})
        space.enabled_features = sorted(set(space.enabled_features) | {job_policy.JOB_REQUESTS})
        space.save(update_fields=["enabled_modules", "enabled_features"])
        tag = uuid4().hex[:8]
        kind = fill(MachineType, tenant.ctx, makerspace=space, name="Census " + tag, slug="census-" + tag)
        queue = fill(ServiceQueue, tenant.ctx, makerspace=space, machine_type=kind, name="Census " + tag)
        values = {name: given(value) if callable(given) else given for name, given in fixed.items()}
        return fill(Job, tenant.ctx, makerspace=space, queue=queue, **{field: value}, **values)
    return build



_QUOTED = {"status": "quoted", "quote_expires_at": lambda value: value + 30 * DAY}
_EXPIRING = _job("quote_expires_at", status="quoted")
_REMINDER = _job("quoted_at", **_QUOTED)
_PICKUP_1 = _job("completed_at", status="completed", pickup_reminders_sent=0)
_PICKUP_2 = _job("completed_at", status="completed", pickup_reminders_sent=1)


def _flow(invoke, tenant, at, row):
    seen = []

    def recorder(job, *args, **kwargs):
        seen.append(job.pk)
        return True
    with mock.patch("apps.machines.service_workflow_review.decline_quote", side_effect=recorder), \
            mock.patch("apps.machines.job_sweeps._remind_quote", side_effect=recorder), \
            mock.patch("apps.machines.job_sweeps._remind_pickup", side_effect=recorder):
        invoke(now=at)
    return [pk for pk in seen if pk == row.pk]


_J = "machines.job_sweeps"
CASES = {
    key(_J, "run_job_flow_sweep"): liveness(key(_J, "run_job_flow_sweep"), (
        (_EXPIRING, "due_lte", ZERO), (_REMINDER, "due_lte", 5 * DAY), (_PICKUP_1, "due_lte", 3 * DAY), (_PICKUP_2, "due_lte", 10 * DAY)),
        _flow, scoped=False, per_probe=True),
}
DATABASE_CASES = set(CASES)
