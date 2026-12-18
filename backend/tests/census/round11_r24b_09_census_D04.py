"""Round 24B shard 09 (decisions 627, 996): half-open report windows.

* ``reports_machine_usage._period_q`` / ``reports_health._period_q``   a ``[start, end)`` window is exactly ``field >= start AND field < end`` (never ``<= end``); a missing bound
                                               adds no clause
* ``ledger_query_filters._filter_common``      the ``due`` window ``[a, b)`` reaches the queryset as ``due_sort >= a`` and ``due_sort < b`` (spy queryset)
* ``reports_machine_health.build_printer_jobs``      a device job counts while ``start <= created_at < end`` (differential, stranger tenant never leaks)
* ``reports_machine_queue.build_service_queue_times``  a stage is a sample while its END instant is in ``[start, end)`` (differential)
"""

from django.db.models import Q

from tests.census.adapters.d04_callables import callable_case
from tests.census.round11_r22b_world_census_D04 import HALF_OPEN, HOUR, window_case
from tests.census.round11_r24b_07_census_D04 import Spy
from tests.census.round11_r24b_world_census_D04 import fill, key, stamp


def period_q(invoke, case, patch):
    start, end = case.bounds
    assert invoke("created_at", (start, end)) == Q(created_at__gte=start) & Q(created_at__lt=end), case.name
    assert invoke("created_at", (start, None)) == Q(created_at__gte=start), case.name
    assert invoke("created_at", (None, end)) == Q(created_at__lt=end), case.name
    assert invoke("created_at", None) == Q(), case.name


def common(invoke, case, patch):
    start, end = case.bounds
    patch.setattr("apps.operations.ledger_query_filters.due_window", lambda space_id, name: (start, end))
    spy = Spy()
    invoke(spy, {"due": "today"}, 1)
    assert spy.calls == [{"due_sort__gte": start, "due_sort__lt": end}], case.name


def machine(tenant):
    from apps.machines.models import Machine, MachineType
    kind = fill(MachineType, tenant.ctx, makerspace=tenant.space, name="Census type")
    tenant.machine = fill(Machine, tenant.ctx, makerspace=tenant.space, machine_type=kind, name="Census machine")
    from apps.machines.models import ServiceQueue
    tenant.queue = fill(ServiceQueue, tenant.ctx, makerspace=tenant.space, name="Census queue", machine_type=kind)


def printer_job(tenant, at, i):
    from apps.devices.models import PrinterJob
    return stamp(fill(PrinterJob, tenant.ctx, makerspace=tenant.space, machine=tenant.machine), created_at=at)


def staged(tenant, at, i):
    from apps.machines.models import MachineServiceRequest
    row = fill(MachineServiceRequest, tenant.ctx, makerspace=tenant.space, queue=tenant.queue)
    return stamp(row, created_at=at - HOUR, accepted_at=at)


def by_range(invoke, tenant, window):
    return invoke(tenant.space.pk, date_range=window)


_MU, _H, _LF, _MH, _MQ = ("operations.reports_machine_usage", "operations.reports_health", "operations.ledger_query_filters",
                          "operations.reports_machine_health", "operations.reports_machine_queue")
CASES = {
    key(_MU, "_period_q"): callable_case(key(_MU, "_period_q"), period_q),
    key(_H, "_period_q"): callable_case(key(_H, "_period_q"), period_q),
    key(_LF, "_filter_common"): callable_case(key(_LF, "_filter_common"), common),
    key(_MH, "build_printer_jobs"): window_case(key(_MH, "build_printer_jobs"), by_range, ((printer_job, HALF_OPEN),), setup=machine),
    key(_MQ, "build_service_queue_times"): window_case(key(_MQ, "build_service_queue_times"), by_range, ((staged, HALF_OPEN),), setup=machine),
}
DATABASE_CASES = {key(_MH, "build_printer_jobs"), key(_MQ, "build_service_queue_times")}
