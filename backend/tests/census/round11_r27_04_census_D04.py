"""Round 27 shard 04 (decisions 627, 760, 996): the machine service-job collection window (``round11_r5_world_census_D04.liveness``).

* ``service_workflow_collect.mark_uncollected``  staff may mark a finished job Not collected once ``now - completed_at >= UNCOLLECTED_AFTER_DAYS`` ELAPSED days
  (``job_policy.UNCOLLECTED_AFTER_DAYS``, 14): refused one microsecond before the 14th elapsed day, allowed AT it and after (not 14 local days - the DST scenarios differ by an hour).
"""
from datetime import timedelta
from unittest import mock
from uuid import uuid4

from tests.census.round11_mk_world_census_D04 import fill
from tests.census.round11_r5_world_census_D04 import liveness
from tests.census.round11_r8_world_census_D04 import new_user
from tests.census.scenarios_census_D04 import key


def finished_job(tenant, value):
    """A COMPLETED service request ready at ``value`` (it waits in a queue: CHECK ``service_req_bucket_xor_queue``)."""
    from apps.machines.models import MachineServiceRequest, MachineType
    from apps.machines.models_service_requests import ServiceQueue
    tag = uuid4().hex[:8]
    kind = fill(MachineType, tenant.ctx, makerspace=tenant.space, name="Census " + tag, slug="census-" + tag)
    queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, machine_type=kind, name="Census " + tag)
    return fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=queue, member=new_user("r27"),
                status=MachineServiceRequest.Status.COMPLETED, completed_at=value)


def uncollect(invoke, tenant, at, row):
    from apps.machines.service_errors import ServiceInvalidTransition
    with mock.patch("apps.machines.notifications_job_flow.notify_job", return_value=None):
        try:
            invoke(row, tenant.actor, now=at)
        except ServiceInvalidTransition as refusal:
            assert "not collected" in str(refusal), refusal  # only the window refusal counts as "not yet"
            return []
    return [row.pk]


_C = "machines.service_workflow_collect"
CASES = {key(_C, "mark_uncollected"): liveness(key(_C, "mark_uncollected"), ((finished_job, "due_lte", timedelta(days=14)),), uncollect, per_probe=True)}
DATABASE_CASES = set(CASES)
