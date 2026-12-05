"""Round 22B shard 14 (decisions 627, 996): machine use logged with an event is half-open ``[start, end)`` like every sibling report.

``build_machine_use_by_event`` counted a link created EXACTLY at ``end`` (``created_at__lte``), so the next local midnight belonged to two
reports. The differential: a link stored at start-1us / start / end-1us / end changes the report only for ``start <= t < end``.
"""
from datetime import timedelta

from tests.census.round11_op_world_census_D04 import event
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, fill, stamp, window_case
from tests.census.scenarios_census_D04 import key


def queue(tenant):
    from apps.machines.models import ServiceQueue
    from apps.machines.models import MachineType
    kind = fill(MachineType, tenant.ctx, makerspace=tenant.space, name="Census type")  # a built-in type must be global, ours is the space's
    tenant.queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, name="Census queue", machine_type=kind)


def link(tenant, at, i):
    from apps.events.models_machine_use import MachineEventLink
    from apps.machines.models import MachineServiceRequest
    request = fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=tenant.queue)
    row = fill(MachineEventLink, tenant.ctx, makerspace=tenant.space, event=event(tenant, at, at + timedelta(hours=1)),
               machine_type=tenant.queue.machine_type, service_request=request, source="requester")
    return stamp(row, created_at=at)


def by_range(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window)


_OP = key("operations.reports_machine_event", "build_machine_use_by_event")
CASES = {_OP: window_case(_OP, by_range, ((link, HALF_OPEN),), setup=queue)}
DATABASE_CASES = set(CASES)
